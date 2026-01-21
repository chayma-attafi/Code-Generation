"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.activate = activate;
exports.deactivate = deactivate;
const vscode = require("vscode");
const axios_1 = require("axios");
const path = require("path");
const child_process_1 = require("child_process");
let serverProcess;
function activate(context) {
    const startBackendCmd = vscode.commands.registerCommand('code-generation.startBackend', async () => {
        await startBackendServer(context);
    });
    const openChatCmd = vscode.commands.registerCommand('code-generation.openChat', async () => {
        await ensureBackend(context);
        const panel = vscode.window.createWebviewPanel('codeGenerationChat', 'Code Generation Chat', vscode.ViewColumn.Two, { enableScripts: true, retainContextWhenHidden: true });
        panel.webview.html = getWebviewContent();
        panel.webview.onDidReceiveMessage(async (message) => {
            if (message.command !== 'chat')
                return;
            const payload = { prompt: message.text, history: message.history || [] };
            const response = await callBackend(context, '/chat', payload);
            const reply = response?.reply || response?.text || 'No response from backend.';
            panel.webview.postMessage({ command: 'response', text: reply });
        });
    });
    const createFileCmd = vscode.commands.registerCommand('code-generation.createFile', async () => {
        await ensureBackend(context);
        const relPath = await vscode.window.showInputBox({
            prompt: 'New file path (relative to workspace)',
            placeHolder: 'src/example.txt'
        });
        if (!relPath)
            return;
        const content = await vscode.window.showInputBox({
            prompt: 'Initial content',
            placeHolder: 'Type content here'
        });
        if (content === undefined)
            return;
        const payload = {
            path: relPath,
            content
        };
        await callBackend(context, '/create', payload, 'File created');
    });
    const updateFileCmd = vscode.commands.registerCommand('code-generation.updateFile', async () => {
        await ensureBackend(context);
        const relPath = await vscode.window.showInputBox({
            prompt: 'File path to update (relative to workspace)',
            placeHolder: 'src/example.txt'
        });
        if (!relPath)
            return;
        const newContent = await vscode.window.showInputBox({
            prompt: 'New content (replaces entire file)'
        });
        if (newContent === undefined)
            return;
        const payload = {
            path: relPath,
            content: newContent
        };
        await callBackend(context, '/update', payload, 'File updated');
    });
    const searchCmd = vscode.commands.registerCommand('code-generation.searchInWorkspace', async () => {
        await ensureBackend(context);
        const query = await vscode.window.showInputBox({
            prompt: 'Search text',
            placeHolder: 'search term'
        });
        if (!query)
            return;
        const payload = { query };
        const results = await callBackend(context, '/search', payload);
        if (!results || !results.matches)
            return;
        const items = results.matches.map((m) => ({
            label: `${m.file}:${m.line}`,
            description: m.preview
        }));
        const pick = await vscode.window.showQuickPick(items, {
            placeHolder: `Matches for "${query}"`
        });
        if (!pick)
            return;
        const [filePart, linePart] = pick.label.split(':');
        const lineNumber = Math.max(parseInt(linePart, 10) - 1, 0);
        const workspaceRoot = getWorkspaceRoot();
        if (!workspaceRoot)
            return;
        const target = vscode.Uri.file(path.join(workspaceRoot, filePart));
        const doc = await vscode.workspace.openTextDocument(target);
        const editor = await vscode.window.showTextDocument(doc, { preview: false });
        const pos = new vscode.Position(lineNumber, 0);
        editor.selection = new vscode.Selection(pos, pos);
        editor.revealRange(new vscode.Range(pos, pos));
    });
    context.subscriptions.push(startBackendCmd, openChatCmd, createFileCmd, updateFileCmd, searchCmd);
}
function deactivate() {
    if (serverProcess) {
        serverProcess.kill();
        serverProcess = undefined;
    }
}
async function ensureBackend(context) {
    if (!serverProcess) {
        await startBackendServer(context);
    }
}
async function startBackendServer(context) {
    if (serverProcess)
        return;
    const workspaceRoot = getWorkspaceRoot();
    if (!workspaceRoot) {
        vscode.window.showErrorMessage('Open a workspace folder first.');
        return;
    }
    const scriptPath = context.asAbsolutePath(path.join('backend', 'server.py'));
    const cwd = path.dirname(scriptPath);
    const config = vscode.workspace.getConfiguration('code-generation');
    const port = config.get('backendPort') || 5050;
    const host = config.get('backendHost') || '127.0.0.1';
    const mcpUrl = config.get('mcpServerUrl') || '';
    serverProcess = (0, child_process_1.spawn)('python', [scriptPath], {
        cwd,
        env: {
            ...process.env,
            WORKSPACE_ROOT: workspaceRoot,
            BACKEND_PORT: String(port),
            BACKEND_HOST: host,
            MCP_SERVER_URL: mcpUrl
        }
    });
    serverProcess.stdout?.on('data', (data) => {
        console.log(`[backend]: ${data}`);
    });
    serverProcess.stderr?.on('data', (data) => {
        console.error(`[backend error]: ${data}`);
    });
    serverProcess.on('close', (code) => {
        console.log(`Backend exited with code ${code}`);
        serverProcess = undefined;
    });
    vscode.window.showInformationMessage('Code Generation backend started.');
}
function getWorkspaceRoot() {
    const folders = vscode.workspace.workspaceFolders;
    if (!folders || folders.length === 0)
        return undefined;
    return folders[0].uri.fsPath;
}
async function callBackend(context, route, payload, okMessage) {
    const config = vscode.workspace.getConfiguration('code-generation');
    const port = config.get('backendPort') || 5050;
    const host = config.get('backendHost') || '127.0.0.1';
    const url = `http://${host}:${port}${route}`;
    try {
        const res = await axios_1.default.post(url, payload, { timeout: 15000 });
        if (okMessage)
            vscode.window.showInformationMessage(okMessage);
        return res.data;
    }
    catch (err) {
        const msg = err?.response?.data?.error || err?.message || 'Backend error';
        vscode.window.showErrorMessage(msg);
    }
}
function getWebviewContent() {
    return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Code Generation Chat</title>
  <style>
    body { font-family: Arial, sans-serif; margin: 0; background: #111; color: #eee; }
    #header { padding: 12px 16px; background: #1b1b1b; border-bottom: 1px solid #2a2a2a; }
    #messages { padding: 16px; height: calc(100vh - 140px); overflow-y: auto; }
    .msg { margin-bottom: 12px; padding: 10px 12px; border-radius: 8px; max-width: 85%; }
    .user { background: #2b6cb0; margin-left: auto; color: #fff; }
    .bot { background: #222; border: 1px solid #333; }
    #input { display: flex; gap: 8px; padding: 12px 16px; border-top: 1px solid #2a2a2a; background: #1b1b1b; }
    #prompt { flex: 1; resize: none; height: 60px; background: #0f0f0f; color: #eee; border: 1px solid #333; border-radius: 6px; padding: 8px; }
    #send { width: 80px; background: #3b82f6; color: #fff; border: none; border-radius: 6px; cursor: pointer; }
  </style>
</head>
<body>
  <div id="header">Code Generation Chat (MCP)</div>
  <div id="messages"></div>
  <div id="input">
    <textarea id="prompt" placeholder="Type a message..."></textarea>
    <button id="send">Send</button>
  </div>
  <script>
    const vscode = acquireVsCodeApi();
    const messages = document.getElementById('messages');
    const prompt = document.getElementById('prompt');
    const sendBtn = document.getElementById('send');
    const history = [];

    function addMessage(text, role) {
      const div = document.createElement('div');
      div.className = 'msg ' + role;
      div.textContent = text;
      messages.appendChild(div);
      messages.scrollTop = messages.scrollHeight;
    }

    function send() {
      const text = prompt.value.trim();
      if (!text) return;
      addMessage(text, 'user');
      history.push({ role: 'user', content: text });
      prompt.value = '';
      vscode.postMessage({ command: 'chat', text, history });
    }

    sendBtn.addEventListener('click', send);
    prompt.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        send();
      }
    });

    window.addEventListener('message', (event) => {
      const msg = event.data;
      if (msg.command === 'response') {
        addMessage(msg.text, 'bot');
        history.push({ role: 'assistant', content: msg.text });
      }
    });
  </script>
</body>
</html>`;
}
//# sourceMappingURL=extension.js.map