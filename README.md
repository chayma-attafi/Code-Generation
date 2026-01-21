# Code Generation VS Code Extension

This is a clean, language-agnostic VS Code extension with a Python backend for basic create/update/search operations.

## Features
- Create files in the workspace
- Update files in the workspace
- Search text in workspace files
- Chat webview backed by MCP (optional) or Groq API

## Structure
```
Code-Generation/
  src/extension.ts
  backend/server.py
  backend/requirements.txt
  package.json
  tsconfig.json
```

## Setup
1) Install extension dependencies
```bash
npm install
```

2) Compile the extension
```bash
npm run compile
```

3) Install backend dependencies
```bash
cd backend
pip install -r requirements.txt
```

## Run
- Press F5 in VS Code to open Extension Development Host
- Run command: `Code Generation: Start Backend`
- Use commands:
  - `Code Generation: Open Chat`
  - `Code Generation: Create File`
  - `Code Generation: Update File`
  - `Code Generation: Search in Workspace`

## MCP
Set `code-generation.mcpServerUrl` in VS Code settings to enable MCP calls. The backend will POST to that URL for `/chat`.

## Groq API (fallback when MCP is not configured)
Create `backend/.env` and set:
```
GROQ_API_KEY=your_key_here
```
Then restart the backend and use `Code Generation: Open Chat`.
