# ProteinDev

Real-time feedback for protein engineering - a VS Code extension that provides immediate lint-like feedback while you edit protein sequences.

## The Core Loop

**CURRENT PROTEIN DESIGN:**
```
edit → wait → run → wait → interpret → realize mistake → repeat
      [hours]
```

**PROTEINDEV:**
```
edit → immediate feedback → small fix → branch → continue
      [seconds]
```

## Features

- **Score sequences** - Get per-residue plausibility scores from ESM models
- **Highlight problems** - Visual indicators for low-confidence regions
- **Suggest fixes** - AI-powered mutation suggestions with explanations
- **Apply and branch** - One-click to create variant sequences

## Setup

### 1. Install Extension Dependencies

```bash
cd proteindev
npm install
npm run compile
```

### 2. Install Python Backend

The backend server runs in `~/.proteindev`. Install dependencies:

```bash
cd ~/.proteindev
pip install -r requirements.txt
```

**Note:** The backend uses ESM2 by default (via `fair-esm`). For better performance, you can optionally install ESM Cambrian:

```bash
pip install esm  # From EvolutionaryScale
```

### 3. First Run

1. **Start the backend server:**
   - In VS Code, press `Cmd+Shift+P` (Mac) or `Ctrl+Shift+P` (Windows/Linux)
   - Run command: `ProteinDev: Start Backend Server`
   - Wait for the model to load (this may take a minute on first run)

2. **Test the extension:**
   - Create a new file `test.fasta`
   - Add a protein sequence in FASTA format:
     ```
     >test_protein
     MVLSPADKTNVKAAWGKVGAHAGEYGAEALERMFLSFPTTKTYFPHFDLSH
     GSAQVKGHGKKVADALTNAVAHVDDMPNALSALSDLHAHKLRVDPVNFKLL
     SHCLLVTLAAHLPAEFTPAVHASLDKFLASVSTVLTSKYR
     ```
   - Press `Cmd+Shift+S` (or run `ProteinDev: Score Sequence`)
   - Check the Problems panel for any warnings

3. **Try mutation suggestions:**
   - Select a region of the sequence
   - Press `Cmd+Shift+M` (or run `ProteinDev: Suggest Mutations`)
   - Choose mutations from the quick pick menu
   - A new variant file will be created automatically

## Usage

### Commands

- **ProteinDev: Score Sequence** (`Cmd+Shift+S` / `Ctrl+Shift+S`)
  - Scores the current sequence and highlights problematic regions
  
- **ProteinDev: Suggest Mutations** (`Cmd+Shift+M` / `Ctrl+Shift+M`)
  - Suggests beneficial mutations for the selected region
  
- **ProteinDev: Start Backend Server**
  - Starts the Python backend server (required before using other commands)

### File Format

The extension recognizes files with extensions:
- `.fasta`
- `.fa`
- `.faa`
- `.seq`

Standard FASTA format:
```
>sequence_name
SEQUENCEHERE
```

### Auto-scoring

The extension automatically scores sequences when you save a FASTA file.

## Troubleshooting

### "Backend server not running"

1. Make sure you've run `ProteinDev: Start Backend Server` first
2. Check that the terminal shows "Ready! Using ESM2-650M" (or similar)
3. Verify the server is accessible at `http://localhost:8000`

### Model loading errors

- **ESM2 not found:** Run `pip install fair-esm`
- **CUDA errors:** The extension will fall back to CPU (slower but works)
- **Out of memory:** Try shorter sequences or use a smaller model

### Extension not activating

- Make sure you've run `npm install` and `npm run compile`
- Check VS Code Developer Console (`Help > Toggle Developer Tools`) for errors
- Verify the extension is loaded in the Extensions panel

## Development

### Building

```bash
npm run compile      # One-time build
npm run watch        # Watch mode for development
```

### Debugging

1. Press `F5` in VS Code to launch Extension Development Host
2. Open a FASTA file in the new window
3. Use the commands to test functionality
4. Check the Debug Console for logs

### Backend Development

The backend server is in `~/.proteindev/server.py`. To modify:

1. Edit `server.py`
2. Restart the server (stop and run `ProteinDev: Start Backend Server` again)
3. The extension will automatically reconnect

## Architecture

```
proteindev/              # VS Code extension (TypeScript)
├── src/
│   └── extension.ts     # Main extension code
├── package.json         # Extension manifest
└── tsconfig.json       # TypeScript config

~/.proteindev/          # Python backend
├── server.py           # FastAPI server with ESM models
└── requirements.txt    # Python dependencies
```

The extension communicates with the backend via HTTP (localhost:8000).

## Next Steps

- [ ] Add structure visualization (Mol* webview)
- [ ] Integrate ESM3 API for generation mode
- [ ] Add variant comparison (side-by-side scoring)
- [ ] Publish to VS Code marketplace

## License

MIT
