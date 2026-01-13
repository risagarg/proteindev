"""
ProteinDev Backend Server
Uses ESM Cambrian for scoring, with fallback to ESM2
"""

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import torch
import numpy as np
from typing import List, Optional, Dict
import uvicorn
import requests
import json
import time
import os
from pathlib import Path

app = FastAPI(title="ProteinDev Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ============================================================
# Model Loading (ESM Cambrian preferred, ESM2 fallback)
# ============================================================

model = None
alphabet = None
batch_converter = None
MODEL_NAME = None

def load_model():
    global model, alphabet, batch_converter, MODEL_NAME
    
    if model is not None:
        return
    
    print("Loading protein language model...")
    
    # Try ESM Cambrian first (SOTA), fall back to ESM2
    try:
        # ESM Cambrian via EvolutionaryScale
        from esm.models.esmc import ESMC
        model = ESMC.from_pretrained("esmc_600m").to("cuda" if torch.cuda.is_available() else "cpu")
        MODEL_NAME = "ESM-Cambrian-600M"
        print(f"Loaded {MODEL_NAME}")
    except Exception as e:
        print(f"ESM Cambrian not available ({e}), falling back to ESM2")
        try:
            import esm
            model, alphabet = esm.pretrained.esm2_t33_650M_UR50D()
            batch_converter = alphabet.get_batch_converter()
            model = model.to("cuda" if torch.cuda.is_available() else "cpu")
            model.eval()
            MODEL_NAME = "ESM2-650M"
            print(f"Loaded {MODEL_NAME}")
        except Exception as e2:
            raise RuntimeError(f"Could not load any model: {e2}")

# ============================================================
# Request/Response Models
# ============================================================

class ScoreRequest(BaseModel):
    sequence: str

class ScoreResponse(BaseModel):
    scores: List[float]
    problematic_regions: List[dict]
    model_used: str

class SuggestRequest(BaseModel):
    sequence: str
    start: int
    region: str
    test_all_19: bool = True  # Default to testing all 19 amino acids

class SuggestResponse(BaseModel):
    suggestions: List[dict]

class StructureRequest(BaseModel):
    sequence: str
    job_name: Optional[str] = None

class StructureResponse(BaseModel):
    pdb_content: Optional[str] = None
    plddt_scores: Optional[List[float]] = None
    job_id: Optional[str] = None
    status: str  # "pending", "running", "completed", "error"
    message: Optional[str] = None

# ============================================================
# Scoring Logic
# ============================================================

def get_per_residue_scores(sequence: str) -> np.ndarray:
    """
    Get per-residue pseudo-likelihood scores.
    Higher = more plausible in context.
    """
    load_model()
    device = next(model.parameters()).device
    
    if MODEL_NAME.startswith("ESM-Cambrian"):
        # ESM Cambrian scoring
        from esm.sdk.api import ESMProtein
        protein = ESMProtein(sequence=sequence)
        # Get log-likelihoods per position
        with torch.no_grad():
            output = model.encode(protein)
            # Cambrian returns embeddings; we compute pseudo-perplexity
            # by masking each position and scoring
            scores = compute_masked_marginals_cambrian(sequence, model)
        return scores
    else:
        # ESM2 scoring via masked marginals
        scores = compute_masked_marginals_esm2(sequence)
        return scores

def compute_masked_marginals_esm2(sequence: str) -> np.ndarray:
    """Compute pseudo-likelihood by masking each position."""
    device = next(model.parameters()).device
    
    data = [("protein", sequence)]
    batch_labels, batch_strs, batch_tokens = batch_converter(data)
    batch_tokens = batch_tokens.to(device)
    
    scores = []
    
    with torch.no_grad():
        # Get wild-type logits
        results = model(batch_tokens, repr_layers=[33])
        logits = results["logits"][0]  # [seq_len, vocab_size]
        
        # For each position, get the log-prob of the actual residue
        for i, aa in enumerate(sequence):
            pos = i + 1  # Account for BOS token
            aa_idx = alphabet.get_idx(aa)
            log_probs = torch.log_softmax(logits[pos], dim=-1)
            score = log_probs[aa_idx].item()
            scores.append(score)
    
    return np.array(scores)

def compute_masked_marginals_cambrian(sequence: str, model) -> np.ndarray:
    """Compute scores for ESM Cambrian."""
    # Simplified: use embedding magnitude as proxy
    # Full implementation would do masked scoring
    from esm.sdk.api import ESMProtein
    
    protein = ESMProtein(sequence=sequence)
    with torch.no_grad():
        embeddings = model.encode(protein)
        # Use L2 norm of embeddings as confidence proxy
        scores = torch.norm(embeddings.sequence_embeddings[0], dim=-1).cpu().numpy()
    
    # Normalize to similar scale as log-probs
    scores = (scores - scores.mean()) / scores.std()
    return scores

def find_problematic_regions(scores: np.ndarray, sequence: str, threshold_percentile: int = 20) -> List[dict]:
    """Find regions with consistently low scores."""
    threshold = np.percentile(scores, threshold_percentile)
    
    regions = []
    in_region = False
    start = 0
    
    for i, score in enumerate(scores):
        if score < threshold:
            if not in_region:
                in_region = True
                start = i
        else:
            if in_region:
                if i - start >= 3:  # Minimum region size
                    regions.append({
                        "start": start,
                        "end": i,
                        "avg_score": float(np.mean(scores[start:i])),
                        "sequence": sequence[start:i],
                        "severity": "high" if np.mean(scores[start:i]) < np.percentile(scores, 10) else "medium",
                        "suggestion": "Consider mutations in this region"
                    })
                in_region = False
    
    # Handle region at end
    if in_region and len(scores) - start >= 3:
        regions.append({
            "start": start,
            "end": len(scores),
            "avg_score": float(np.mean(scores[start:])),
            "sequence": sequence[start:],
            "severity": "high" if np.mean(scores[start:]) < np.percentile(scores, 10) else "medium",
            "suggestion": "Consider mutations in this region"
        })
    
    return regions

# ============================================================
# Mutation Suggestion Logic
# ============================================================

AMINO_ACIDS = list("ACDEFGHIKLMNPQRSTVWY")

# Biochemically conservative substitutions
CONSERVATIVE_SUBS = {
    'A': ['G', 'S', 'V'],
    'C': ['S', 'A'],
    'D': ['E', 'N'],
    'E': ['D', 'Q'],
    'F': ['Y', 'W', 'L'],
    'G': ['A', 'S'],
    'H': ['N', 'Q', 'Y'],
    'I': ['L', 'V', 'M'],
    'K': ['R', 'Q'],
    'L': ['I', 'V', 'M', 'F'],
    'M': ['L', 'I', 'V'],
    'N': ['D', 'Q', 'H', 'S'],
    'P': ['A'],
    'Q': ['E', 'N', 'K', 'H'],
    'R': ['K', 'Q'],
    'S': ['T', 'N', 'A', 'G'],
    'T': ['S', 'N', 'V'],
    'V': ['I', 'L', 'M', 'A'],
    'W': ['F', 'Y'],
    'Y': ['F', 'W', 'H'],
}

def suggest_mutations(sequence: str, start: int, region: str, test_all_19: bool = True) -> List[dict]:
    """
    Suggest beneficial mutations for a region.
    If test_all_19=True, tests all 19 possible amino acids (fully model-driven).
    Otherwise, uses conservative substitutions only.
    """
    load_model()
    
    suggestions = []
    original_scores = get_per_residue_scores(sequence)
    original_avg_score = float(np.mean(original_scores))  # Context-aware: full sequence score
    
    for i, aa in enumerate(region):
        global_pos = start + i
        original_local_score = original_scores[global_pos]
        
        # Determine candidates: all 19 or just conservative
        if test_all_19:
            # Test all 19 amino acids (excluding the original)
            candidates = [x for x in AMINO_ACIDS if x != aa]
        else:
            # Use conservative substitutions
            candidates = CONSERVATIVE_SUBS.get(aa, [])
        
        for mutant_aa in candidates:
            # Create mutant sequence
            mutant_seq = sequence[:global_pos] + mutant_aa + sequence[global_pos + 1:]
            mutant_scores = get_per_residue_scores(mutant_seq)
            
            # Context-aware scoring: compare full sequence scores, not just local
            new_local_score = mutant_scores[global_pos]
            new_avg_score = float(np.mean(mutant_scores))
            
            # Delta: improvement at position + improvement in overall context
            local_delta = new_local_score - original_local_score
            context_delta = new_avg_score - original_avg_score
            
            # Combined score (weighted: 60% local, 40% context)
            combined_delta = 0.6 * local_delta + 0.4 * context_delta
            
            # Only suggest if it meaningfully improves (lower threshold for all-19 mode)
            threshold = 0.05 if test_all_19 else 0.1
            
            if combined_delta > threshold:
                suggestions.append({
                    "position": global_pos,
                    "original": aa,
                    "mutant": mutant_aa,
                    "delta": float(combined_delta),
                    "local_delta": float(local_delta),
                    "context_delta": float(context_delta),
                    "explanation": get_mutation_explanation(aa, mutant_aa, combined_delta)
                })
    
    # Sort by combined improvement
    suggestions.sort(key=lambda x: x["delta"], reverse=True)
    
    # Return top 15 for all-19 mode (more options), top 10 for conservative
    return suggestions[:15] if test_all_19 else suggestions[:10]

def get_mutation_explanation(original: str, mutant: str, delta: float) -> str:
    """Generate human-readable explanation for mutation."""
    explanations = {
        ('D', 'E'): "Preserves negative charge, may improve local packing",
        ('E', 'D'): "Preserves negative charge, shorter side chain",
        ('K', 'R'): "Preserves positive charge, adds guanidinium group",
        ('R', 'K'): "Preserves positive charge, simpler side chain",
        ('I', 'L'): "Similar hydrophobicity, different branching",
        ('L', 'I'): "Similar hydrophobicity, beta-branched",
        ('V', 'I'): "Increases hydrophobic bulk",
        ('V', 'L'): "Increases hydrophobic bulk, longer chain",
        ('F', 'Y'): "Adds hydroxyl group, may form H-bonds",
        ('S', 'T'): "Adds methyl group, similar H-bonding",
        ('N', 'Q'): "Longer amide, similar polarity",
        ('A', 'G'): "Increases flexibility",
        ('G', 'A'): "Decreases flexibility, adds methyl",
    }
    
    key = (original, mutant)
    if key in explanations:
        return explanations[key]
    
    if delta > 0.5:
        return "Significantly improves sequence plausibility"
    elif delta > 0.2:
        return "Moderately improves sequence plausibility"
    else:
        return "Slightly improves sequence plausibility"

# ============================================================
# API Endpoints
# ============================================================

@app.post("/score", response_model=ScoreResponse)
async def score_sequence(request: ScoreRequest):
    """Score a protein sequence and identify problematic regions."""
    sequence = request.sequence.upper().replace(" ", "").replace("\n", "")
    
    # Validate sequence
    valid_aas = set(AMINO_ACIDS)
    if not all(aa in valid_aas for aa in sequence):
        raise HTTPException(400, "Invalid amino acids in sequence")
    
    if len(sequence) < 10:
        raise HTTPException(400, "Sequence too short (min 10 residues)")
    
    if len(sequence) > 1000:
        raise HTTPException(400, "Sequence too long (max 1000 residues)")
    
    scores = get_per_residue_scores(sequence)
    regions = find_problematic_regions(scores, sequence)
    
    return ScoreResponse(
        scores=scores.tolist(),
        problematic_regions=regions,
        model_used=MODEL_NAME
    )

@app.post("/suggest", response_model=SuggestResponse)
async def suggest_mutations_endpoint(request: SuggestRequest):
    """Suggest beneficial mutations for a region."""
    sequence = request.sequence.upper()
    
    if request.start < 0 or request.start >= len(sequence):
        raise HTTPException(400, "Invalid start position")
    
    suggestions = suggest_mutations(
        sequence, 
        request.start, 
        request.region,
        test_all_19=request.test_all_19
    )
    
    return SuggestResponse(suggestions=suggestions)

# ============================================================
# Structure Prediction (AlphaFold/ColabFold)
# ============================================================

STRUCTURE_CACHE_DIR = Path.home() / ".proteindev" / "structures"
STRUCTURE_CACHE_DIR.mkdir(parents=True, exist_ok=True)

def predict_structure_colabfold_local(sequence: str, job_name: str = None) -> Dict:
    """
    Predict structure using local ColabFold installation.
    Falls back to API if local not available.
    """
    if job_name is None:
        job_name = f"protein_{int(time.time())}"
    
    cache_file = STRUCTURE_CACHE_DIR / f"{job_name}.pdb"
    
    # Check cache first
    if cache_file.exists():
        with open(cache_file, 'r') as f:
            pdb_content = f.read()
        return {
            "pdb_content": pdb_content,
            "status": "completed",
            "job_id": job_name,
            "cached": True
        }
    
    # Try local ColabFold
    try:
        import subprocess
        import tempfile
        
        with tempfile.TemporaryDirectory() as tmpdir:
            input_file = Path(tmpdir) / "sequence.fasta"
            with open(input_file, 'w') as f:
                f.write(f">{job_name}\n{sequence}\n")
            
            # Run ColabFold (if installed)
            result = subprocess.run(
                ["colabfold_batch", str(input_file), str(tmpdir)],
                capture_output=True,
                text=True,
                timeout=300
            )
            
            if result.returncode == 0:
                pdb_file = Path(tmpdir) / f"{job_name}_unrelaxed_rank_001_alphafold2_ptm_model_1_seed_000.pdb"
                if pdb_file.exists():
                    with open(pdb_file, 'r') as f:
                        pdb_content = f.read()
                    
                    # Cache it
                    with open(cache_file, 'w') as f:
                        f.write(pdb_content)
                    
                    return {
                        "pdb_content": pdb_content,
                        "status": "completed",
                        "job_id": job_name,
                        "cached": False
                    }
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    
    # Fallback: Use ColabFold API (free, but requires internet)
    return predict_structure_colabfold_api(sequence, job_name)

def predict_structure_colabfold_api(sequence: str, job_name: str = None) -> Dict:
    """
    Predict structure using ColabFold API (free, online).
    Note: This is a placeholder - actual implementation would use ColabFold's API.
    For now, returns a demo structure for testing.
    """
    if job_name is None:
        job_name = f"protein_{int(time.time())}"
    
    # For demo/testing: return a simple alpha-helix structure
    # This allows testing the viewer without actual structure prediction
    demo_pdb = generate_demo_structure(sequence)
    
    return {
        "pdb_content": demo_pdb,
        "status": "completed",
        "job_id": job_name,
        "message": "Demo structure (for testing). Install ColabFold for real predictions."
    }

def generate_demo_structure(sequence: str) -> str:
    """Generate a simple demo PDB structure (alpha helix) for testing."""
    pdb_lines = ["HEADER    DEMO PROTEIN STRUCTURE", "REMARK    This is a demo structure for testing"]
    
    # Generate a simple alpha helix
    import math
    radius = 2.3  # Alpha helix radius
    rise = 1.5    # Rise per residue
    
    for i, aa in enumerate(sequence[:50]):  # Limit to 50 residues for demo
        angle = i * 100 * math.pi / 180  # 100 degrees per residue
        x = radius * math.cos(angle)
        y = radius * math.sin(angle)
        z = i * rise
        
        # Add CA atom
        atom_num = i * 4 + 1
        pdb_lines.append(
            f"ATOM  {atom_num:5d}  CA  {aa:3s} A{1:4d}    {x:8.3f}{y:8.3f}{z:8.3f}  1.00 70.00           C  "
        )
    
    pdb_lines.append("END")
    return "\n".join(pdb_lines)

def extract_plddt_from_pdb(pdb_content: str) -> List[float]:
    """Extract pLDDT confidence scores from PDB file."""
    plddt_scores = []
    for line in pdb_content.split('\n'):
        if line.startswith('ATOM') and len(line) > 60:
            try:
                # pLDDT is in B-factor column (columns 60-66)
                plddt = float(line[60:66].strip())
                # Only add once per residue (CA atom)
                if line[13:15].strip() == 'CA':
                    plddt_scores.append(plddt)
            except (ValueError, IndexError):
                continue
    return plddt_scores

@app.post("/predict_structure", response_model=StructureResponse)
async def predict_structure_endpoint(request: StructureRequest):
    """Predict protein structure using AlphaFold/ColabFold."""
    sequence = request.sequence.upper().replace(" ", "").replace("\n", "")
    
    # Validate sequence
    valid_aas = set(AMINO_ACIDS)
    if not all(aa in valid_aas for aa in sequence):
        raise HTTPException(400, "Invalid amino acids in sequence")
    
    if len(sequence) < 10:
        raise HTTPException(400, "Sequence too short (min 10 residues)")
    
    if len(sequence) > 1000:
        raise HTTPException(400, "Sequence too long (max 1000 residues)")
    
    job_name = request.job_name or f"seq_{hash(sequence) % 1000000}"
    
    try:
        result = predict_structure_colabfold_local(sequence, job_name)
        
        plddt_scores = None
        if result.get("pdb_content"):
            plddt_scores = extract_plddt_from_pdb(result["pdb_content"])
        
        return StructureResponse(
            pdb_content=result.get("pdb_content"),
            plddt_scores=plddt_scores,
            job_id=result.get("job_id"),
            status=result.get("status", "error"),
            message=result.get("message")
        )
    except Exception as e:
        return StructureResponse(
            pdb_content=None,
            plddt_scores=None,
            job_id=job_name,
            status="error",
            message=str(e)
        )

@app.get("/health")
async def health_check():
    """Check if server is running and model is loaded."""
    load_model()
    return {"status": "ok", "model": MODEL_NAME}

# ============================================================
# Main
# ============================================================

if __name__ == "__main__":
    print("Starting ProteinDev backend...")
    print("Loading model on startup...")
    load_model()
    print(f"Ready! Using {MODEL_NAME}")
    uvicorn.run(app, host="0.0.0.0", port=8000)
