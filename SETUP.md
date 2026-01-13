# Quick Setup Guide

## Step-by-Step First-Time Setup

### 1. Install Extension Dependencies

```bash
cd /Users/risagarg/proteindev
npm install
npm run compile
```

This will:
- Install TypeScript, VS Code API types, and axios
- Compile the extension to `out/extension.js`

**Expected output:** Should complete without errors. You'll see a new `node_modules/` folder and `out/` folder.

### 2. Install Python Backend Dependencies

```bash
cd ~/.proteindev
pip install -r requirements.txt
```

**Note:** This will download PyTorch and ESM models, which can be large (several GB). Make sure you have:
- Python 3.8+
- pip
- Sufficient disk space (~5-10GB for models)

**Expected output:** Installation will take several minutes. You should see packages like `torch`, `fair-esm`, `fastapi` being installed.

### 3. Test Backend Server (Optional but Recommended)

Before using the extension, test that the backend works:

```bash
cd ~/.proteindev
python server.py
```

**Expected output:**
```
Starting ProteinDev backend...
Loading protein language model...
Loaded ESM2-650M
Ready! Using ESM2-650M
INFO:     Started server process
INFO:     Uvicorn running on http://0.0.0.0:8000
```

Press `Ctrl+C` to stop it. The extension will start it automatically when needed.

### 4. Open Extension in VS Code

```bash
cd /Users/risagarg/proteindev
code .
```

Or open VS Code and use `File > Open Folder` to select the `proteindev` directory.

### 5. Launch Extension in Debug Mode

1. Press `F5` in VS Code
2. A new "Extension Development Host" window will open
3. This is where you'll test the extension

### 6. Test the Extension

In the Extension Development Host window:

1. **Create a test file:**
   - `File > New File`
   - Save as `test.fasta`
   - Add this content:
     ```
     >hemoglobin_alpha
     MVLSPADKTNVKAAWGKVGAHAGEYGAEALERMFLSFPTTKTYFPHFDLSH
     GSAQVKGHGKKVADALTNAVAHVDDMPNALSALSDLHAHKLRVDPVNFKLL
     SHCLLVTLAAHLPAEFTPAVHASLDKFLASVSTVLTSKYR
     ```

2. **Start the backend:**
   - Press `Cmd+Shift+P` (Mac) or `Ctrl+Shift+P` (Windows/Linux)
   - Type: `ProteinDev: Start Backend Server`
   - Wait for "Ready!" message in the terminal

3. **Score the sequence:**
   - With `test.fasta` open, press `Cmd+Shift+S` (Mac) or `Ctrl+Shift+S`
   - You should see a status message, then either:
     - "✓ Sequence looks good!" (if no problems)
     - "Found X problematic region(s)" (if issues detected)

4. **Try mutation suggestions:**
   - Select a portion of the sequence (e.g., select "KVGAHAGEYGA")
   - Press `Cmd+Shift+M` (Mac) or `Ctrl+Shift+M`
   - A menu will appear with mutation suggestions
   - Select one or more mutations
   - A new variant file will open automatically

## Troubleshooting

### "npm: command not found"
Install Node.js from https://nodejs.org/ (LTS version recommended)

### "pip: command not found"
Install Python from https://www.python.org/ (Python 3.8+)

### Backend fails to start
- Check Python version: `python --version` (should be 3.8+)
- Try: `python3 server.py` instead of `python server.py`
- Check if port 8000 is already in use: `lsof -i :8000`

### Model loading takes forever
- First-time model download can take 10-20 minutes
- Check your internet connection
- Models are cached, so subsequent runs are faster

### Extension commands don't appear
- Make sure you've run `npm install` and `npm run compile`
- Restart VS Code
- Check the Developer Console (`Help > Toggle Developer Tools`) for errors

## What's Next?

Once everything works:
- Try editing sequences and see real-time feedback
- Experiment with different protein sequences
- Check the Problems panel for detailed diagnostics
- Create variants and compare them side-by-side

For more details, see [README.md](README.md).
