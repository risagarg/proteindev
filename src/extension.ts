import * as vscode from 'vscode';
import axios from 'axios';

const BACKEND_URL = 'http://localhost:8000';

// Store diagnostics for problems
let diagnosticCollection: vscode.DiagnosticCollection;
let extensionContext: vscode.ExtensionContext | undefined = undefined;

export function activate(context: vscode.ExtensionContext) {
    console.log('ProteinDev is now active');
    vscode.window.showInformationMessage('ProteinDev extension activated!');
    extensionContext = context; // Store context for structure viewer

    // Create diagnostic collection for highlighting problems
    diagnosticCollection = vscode.languages.createDiagnosticCollection('proteindev');
    context.subscriptions.push(diagnosticCollection);

    // Command: Score Sequence
    const scoreCmd = vscode.commands.registerCommand('proteindev.scoreSequence', async () => {
        console.log('Score Sequence command called');
        vscode.window.showInformationMessage('Score Sequence command triggered');
        
        const editor = vscode.window.activeTextEditor;
        if (!editor) {
            vscode.window.showErrorMessage('No active editor. Please open a FASTA file first.');
            return;
        }

        const document = editor.document;
        const fileText = document.getText();
        console.log('File content length:', fileText.length);
        console.log('File language:', document.languageId);
        console.log('File name:', document.fileName);
        
        const sequence = extractSequence(fileText);
        console.log('Extracted sequence length:', sequence?.length || 0);
        
        if (!sequence) {
            vscode.window.showErrorMessage(
                'No valid protein sequence found. Make sure the file contains amino acid sequences (A-Z letters only, excluding FASTA headers starting with >).'
            );
            return;
        }

        console.log('Calling scoreSequence with sequence length:', sequence.length);
        await scoreSequence(sequence, document);
    });

    // Command: Suggest Mutations
    const suggestCmd = vscode.commands.registerCommand('proteindev.suggestMutations', async () => {
        const editor = vscode.window.activeTextEditor;
        if (!editor) return;

        const selection = editor.selection;
        if (selection.isEmpty) {
            vscode.window.showInformationMessage('Select a region to get mutation suggestions');
            return;
        }

        const document = editor.document;
        const fullSequence = extractSequence(document.getText());
        if (!fullSequence) {
            vscode.window.showErrorMessage('No valid protein sequence found');
            return;
        }
        const selectedText = document.getText(selection);
        
        // Calculate start position in sequence
        const startPos = getSequencePosition(document.getText(), selection.start);
        
        await suggestMutations(fullSequence, startPos, selectedText.replace(/[^A-Z]/gi, ''));
    });

    // Command: Start Backend Server
    const startServerCmd = vscode.commands.registerCommand('proteindev.startServer', async () => {
        try {
            const terminal = vscode.window.createTerminal({
                name: 'ProteinDev Backend',
                cwd: process.env.HOME + '/.proteindev'
            });
            terminal.show();
            terminal.sendText('python3 server.py');
        } catch (error: any) {
            vscode.window.showErrorMessage(`Failed to start terminal: ${error.message}. Please start the server manually: cd ~/.proteindev && python3 server.py`);
        }
    });

    // Command: Show Structure Viewer
    const showStructureCmd = vscode.commands.registerCommand('proteindev.showStructure', async () => {
        const editor = vscode.window.activeTextEditor;
        if (!editor) {
            vscode.window.showErrorMessage('No active editor');
            return;
        }

        const document = editor.document;
        const sequence = extractSequence(document.getText());
        
        if (!sequence) {
            vscode.window.showErrorMessage('No valid protein sequence found');
            return;
        }

        await showStructureViewer(sequence, context, structureViewerPanel);
    });

    context.subscriptions.push(scoreCmd, suggestCmd, startServerCmd, showStructureCmd);

    // Auto-score on save (optional, can be toggled)
    vscode.workspace.onDidSaveTextDocument(async (document) => {
        if (document.languageId === 'fasta') {
            const sequence = extractSequence(document.getText());
            if (sequence) {
                await scoreSequence(sequence, document);
            }
        }
    });
}

// Extract protein sequence from FASTA format
function extractSequence(text: string): string | null {
    if (!text || text.trim().length === 0) {
        return null;
    }
    
    const lines = text.split('\n');
    const sequenceLines = lines.filter(line => !line.startsWith('>') && line.trim().length > 0);
    
    if (sequenceLines.length === 0) {
        return null;
    }
    
    let sequence = sequenceLines.join('').replace(/[^A-Za-z]/g, '').toUpperCase();
    
    // Remove any whitespace that might have been missed
    sequence = sequence.replace(/\s+/g, '');
    
    if (sequence.length === 0) {
        return null;
    }
    
    // Validate it's a protein sequence
    const validAAs = new Set('ACDEFGHIKLMNPQRSTVWY');
    const isProtein = [...sequence].every(aa => validAAs.has(aa));
    
    if (!isProtein) {
        console.log('Invalid amino acids found in sequence');
        return null;
    }
    
    return sequence;
}

// Get position in sequence accounting for FASTA headers and newlines
function getSequencePosition(text: string, position: vscode.Position): number {
    const lines = text.split('\n');
    let seqPos = 0;
    
    for (let i = 0; i < position.line; i++) {
        if (!lines[i].startsWith('>')) {
            seqPos += lines[i].replace(/[^A-Z]/gi, '').length;
        }
    }
    
    // Add position within current line
    const currentLine = lines[position.line];
    if (!currentLine.startsWith('>')) {
        const beforeCursor = currentLine.substring(0, position.character);
        seqPos += beforeCursor.replace(/[^A-Z]/gi, '').length;
    }
    
    return seqPos;
}

// Call backend to score sequence
async function scoreSequence(sequence: string, document: vscode.TextDocument) {
    console.log('scoreSequence function called');
    const statusBar = vscode.window.setStatusBarMessage('$(loading~spin) Scoring sequence...');
    
    try {
        console.log('Making request to:', `${BACKEND_URL}/score`);
        console.log('Sequence (first 50 chars):', sequence.substring(0, 50));
        
        const response = await axios.post(`${BACKEND_URL}/score`, {
            sequence: sequence
        }, { timeout: 60000 });
        
        console.log('Response received:', response.status);

        const { scores, problematic_regions } = response.data;
        
        // Clear old diagnostics
        diagnosticCollection.clear();
        
        // Create diagnostics for problematic regions
        const diagnostics: vscode.Diagnostic[] = [];
        
        for (const region of problematic_regions) {
            const range = getDocumentRange(document, region.start, region.end);
            const severity = region.severity === 'high' 
                ? vscode.DiagnosticSeverity.Error 
                : vscode.DiagnosticSeverity.Warning;
            
            const diagnostic = new vscode.Diagnostic(
                range,
                `Low confidence region (avg score: ${region.avg_score.toFixed(2)}). ${region.suggestion}`,
                severity
            );
            diagnostic.source = 'ProteinDev';
            diagnostics.push(diagnostic);
        }
        
        diagnosticCollection.set(document.uri, diagnostics);
        
        const numProblems = problematic_regions.length;
        if (numProblems === 0) {
            vscode.window.showInformationMessage('✓ Sequence looks good! No problematic regions detected.');
        } else {
            vscode.window.showWarningMessage(
                `Found ${numProblems} problematic region(s). Check the Problems panel.`
            );
        }
        
        // Optionally auto-show structure viewer (if enabled in settings)
        // For now, we'll make it manual via command
        
    } catch (error: any) {
        if (error.code === 'ECONNREFUSED') {
            vscode.window.showErrorMessage(
                'Backend server not running. Run "ProteinDev: Start Backend Server" first.'
            );
        } else {
            vscode.window.showErrorMessage(`Scoring failed: ${error.message}`);
        }
    } finally {
        statusBar.dispose();
    }
}

// Convert sequence positions to document range
function getDocumentRange(document: vscode.TextDocument, seqStart: number, seqEnd: number): vscode.Range {
    const text = document.getText();
    const lines = text.split('\n');
    
    let currentSeqPos = 0;
    let startLine = 0, startChar = 0;
    let endLine = 0, endChar = 0;
    let foundStart = false;
    
    for (let lineNum = 0; lineNum < lines.length; lineNum++) {
        const line = lines[lineNum];
        if (line.startsWith('>')) continue;
        
        for (let charNum = 0; charNum < line.length; charNum++) {
            if (/[A-Z]/i.test(line[charNum])) {
                if (currentSeqPos === seqStart) {
                    startLine = lineNum;
                    startChar = charNum;
                    foundStart = true;
                }
                if (currentSeqPos === seqEnd - 1) {
                    endLine = lineNum;
                    endChar = charNum + 1;
                    return new vscode.Range(startLine, startChar, endLine, endChar);
                }
                currentSeqPos++;
            }
        }
    }
    
    return new vscode.Range(0, 0, 0, 0);
}

// Call backend for mutation suggestions
async function suggestMutations(fullSequence: string, startPos: number, selectedRegion: string) {
    const statusBar = vscode.window.setStatusBarMessage('$(loading~spin) Finding mutations...');
    
    try {
        const response = await axios.post(`${BACKEND_URL}/suggest`, {
            sequence: fullSequence,
            start: startPos,
            region: selectedRegion
        }, { timeout: 60000 });

        const { suggestions } = response.data;
        
        if (suggestions.length === 0) {
            vscode.window.showInformationMessage('No beneficial mutations found for this region.');
            return;
        }

        // Show quick pick with mutation options
        interface MutationItem extends vscode.QuickPickItem {
            mutation: any;
        }
        
        const items: MutationItem[] = suggestions.map((s: any) => ({
            label: `${s.original}${s.position + 1}${s.mutant}`,
            description: `Δscore: ${s.delta > 0 ? '+' : ''}${s.delta.toFixed(3)}`,
            detail: s.explanation,
            mutation: s
        }));

        const selected = await vscode.window.showQuickPick(items, {
            placeHolder: 'Select mutations to apply',
            canPickMany: true
        });

        if (selected && selected.length > 0) {
            await applyMutations(fullSequence, selected.map(s => (s as MutationItem).mutation));
        }
        
    } catch (error: any) {
        vscode.window.showErrorMessage(`Suggestion failed: ${error.message}`);
    } finally {
        statusBar.dispose();
    }
}

// Apply selected mutations and create new variant
async function applyMutations(sequence: string, mutations: any[]) {
    let newSequence = sequence.split('');
    
    // Sort by position descending so indices don't shift
    mutations.sort((a, b) => b.position - a.position);
    
    for (const mut of mutations) {
        newSequence[mut.position] = mut.mutant;
    }
    
    const mutantSeq = newSequence.join('');
    const mutationStr = mutations.map(m => `${m.original}${m.position + 1}${m.mutant}`).join('_');
    
    // Create new file with variant
    const newDoc = await vscode.workspace.openTextDocument({
        content: `>variant_${mutationStr}\n${mutantSeq.match(/.{1,60}/g)?.join('\n')}`,
        language: 'fasta'
    });
    
    await vscode.window.showTextDocument(newDoc, { viewColumn: vscode.ViewColumn.Beside });
    vscode.window.showInformationMessage(`Created variant with ${mutations.length} mutation(s)`);
}

// Structure Viewer using Mol*
let structureViewerPanel: vscode.WebviewPanel | undefined = undefined;

async function showStructureViewer(sequence: string, context: vscode.ExtensionContext, existingPanel?: vscode.WebviewPanel) {
    // Create or reveal webview panel
    if (existingPanel) {
        structureViewerPanel = existingPanel;
        structureViewerPanel.reveal();
    } else if (structureViewerPanel) {
        structureViewerPanel.reveal();
    } else {
        structureViewerPanel = vscode.window.createWebviewPanel(
            'proteinStructure',
            'Protein Structure Viewer',
            vscode.ViewColumn.Beside,
            {
                enableScripts: true,
                retainContextWhenHidden: true
            }
        );

        structureViewerPanel.onDidDispose(() => {
            structureViewerPanel = undefined;
        });
    }

    // Get structure from backend
    const statusBar = vscode.window.setStatusBarMessage('$(loading~spin) Predicting structure...');
    
    try {
        const response = await axios.post(`${BACKEND_URL}/predict_structure`, {
            sequence: sequence
        }, { timeout: 300000 }); // 5 minute timeout for structure prediction

        const { pdb_content, plddt_scores, status, message } = response.data;

        if (status === 'error' || !pdb_content) {
            vscode.window.showErrorMessage(`Structure prediction failed: ${message || 'Unknown error'}`);
            structureViewerPanel.webview.html = getErrorWebviewContent(message || 'Structure prediction failed');
            return;
        }

        // Show structure in webview
        structureViewerPanel.webview.html = getStructureWebviewContent(pdb_content, plddt_scores || []);
        vscode.window.showInformationMessage('Structure loaded successfully!');
        
    } catch (error: any) {
        vscode.window.showErrorMessage(`Structure prediction failed: ${error.message}`);
        structureViewerPanel.webview.html = getErrorWebviewContent(error.message);
    } finally {
        statusBar.dispose();
    }
}

function getStructureWebviewContent(pdbContent: string, plddtScores: number[]): string {
    // Escape PDB content for HTML
    const escapedPdb = pdbContent.replace(/</g, '&lt;').replace(/>/g, '&gt;');
    
    return `<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Protein Structure Viewer</title>
    <script src="https://cdn.jsdelivr.net/npm/molstar@3.0.0/build/viewer/molstar.min.js"></script>
    <style>
        body {
            margin: 0;
            padding: 0;
            font-family: var(--vscode-font-family);
            background: var(--vscode-editor-background);
            color: var(--vscode-editor-foreground);
        }
        #molstar-container {
            width: 100%;
            height: 100vh;
            position: relative;
        }
        .info-panel {
            position: absolute;
            top: 10px;
            right: 10px;
            background: var(--vscode-editor-background);
            padding: 10px;
            border-radius: 4px;
            box-shadow: 0 2px 8px rgba(0,0,0,0.3);
            z-index: 1000;
            max-width: 300px;
        }
        .plddt-legend {
            margin-top: 10px;
        }
        .plddt-bar {
            height: 20px;
            background: linear-gradient(to right, 
                #ff0000 0%, 
                #ff8800 25%, 
                #ffaa00 50%, 
                #aacc00 75%, 
                #00ff00 100%);
            border-radius: 2px;
            margin-top: 5px;
        }
    </style>
</head>
<body>
    <div id="molstar-container"></div>
    <div class="info-panel">
        <h3>Structure Viewer</h3>
        <p>pLDDT Score: ${plddtScores.length > 0 ? (plddtScores.reduce((a, b) => a + b, 0) / plddtScores.length).toFixed(1) : 'N/A'}</p>
        <div class="plddt-legend">
            <small>Confidence: Very Low (red) → Very High (green)</small>
            <div class="plddt-bar"></div>
        </div>
    </div>
    
    <script>
        const plugin = new molstar.Plugin({
            target: document.getElementById('molstar-container'),
            viewportBackgroundColor: molstar.Color.fromHexString('#000000'),
            layout: {
                initial: {
                    isExpanded: false,
                    showControls: false
                }
            }
        });

        // Load PDB structure
        const pdbData = \`${escapedPdb}\`;
        
        plugin.clear();
        plugin.loadPdb(pdbData, {
            format: 'pdb',
            isBinary: false
        }).then(() => {
            plugin.visual.setFocus([0, 0, 0], 0);
            plugin.visual.resetCamera();
        }).catch(err => {
            console.error('Error loading structure:', err);
            document.getElementById('molstar-container').innerHTML = 
                '<p style="color: red;">Error loading structure. Check console for details.</p>';
        });
    </script>
</body>
</html>`;
}

function getErrorWebviewContent(errorMessage: string): string {
    return `<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <style>
        body {
            font-family: var(--vscode-font-family);
            background: var(--vscode-editor-background);
            color: var(--vscode-editor-foreground);
            padding: 20px;
        }
        .error {
            color: var(--vscode-errorForeground);
        }
    </style>
</head>
<body>
    <h2>Structure Prediction Error</h2>
    <p class="error">${errorMessage}</p>
    <p>To use structure prediction, you need to:</p>
    <ul>
        <li>Install ColabFold locally: <code>pip install colabfold</code></li>
        <li>Or configure AlphaFold API access</li>
    </ul>
</body>
</html>`;
}

export function deactivate() {
    diagnosticCollection?.dispose();
    structureViewerPanel?.dispose();
}
