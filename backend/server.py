from __future__ import annotations

import json
import os
from pathlib import Path
from typing import List, Dict, Any, Optional
from urllib import request as urlrequest
from urllib.error import URLError, HTTPError

import requests
from dotenv import load_dotenv

from flask import Flask, request, jsonify
from flask_cors import CORS

load_dotenv()

app = Flask(__name__)
CORS(app)

WORKSPACE_ROOT = Path(os.environ.get('WORKSPACE_ROOT', '')).resolve()
BACKEND_HOST = os.environ.get('BACKEND_HOST', '127.0.0.1')
BACKEND_PORT = int(os.environ.get('BACKEND_PORT', '5050'))
MCP_SERVER_URL = os.environ.get('MCP_SERVER_URL', '').strip()
GROQ_API_KEY = os.environ.get('GROQ_API_KEY', '').strip()

MAX_FILE_BYTES = 1024 * 1024  # 1 MB
TEXT_EXTENSIONS = {
    '.ts', '.js', '.py', '.md', '.json', '.txt', '.yml', '.yaml', '.toml',
    '.java', '.cs', '.cpp', '.c', '.h', '.go', '.rs', '.rb', '.php',
    '.html', '.css', '.scss', '.sql', '.xml'
}


def _ensure_workspace() -> Optional[str]:
    if not WORKSPACE_ROOT or not WORKSPACE_ROOT.exists():
        return 'WORKSPACE_ROOT is not set or does not exist.'
    return None


def _safe_path(rel_path: str) -> Path:
    candidate = (WORKSPACE_ROOT / rel_path).resolve()
    if not str(candidate).startswith(str(WORKSPACE_ROOT)):
        raise ValueError('Path escapes workspace root.')
    return candidate


def _read_text(path: Path) -> str:
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError('File too large to read.')
    return path.read_text(encoding='utf-8', errors='replace')


def _list_files() -> List[Path]:
    files: List[Path] = []
    for root, _, filenames in os.walk(WORKSPACE_ROOT):
        if 'node_modules' in root or '.git' in root:
            continue
        for name in filenames:
            p = Path(root) / name
            if p.suffix.lower() in TEXT_EXTENSIONS:
                files.append(p)
    return files


def _call_mcp(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not MCP_SERVER_URL:
        return {'enabled': False, 'error': 'MCP server URL not configured.'}

    data = json.dumps(payload).encode('utf-8')
    req = urlrequest.Request(
        MCP_SERVER_URL,
        data=data,
        headers={'Content-Type': 'application/json'},
        method='POST'
    )
    try:
        with urlrequest.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode('utf-8', errors='replace')
            try:
                return {'enabled': True, 'result': json.loads(raw)}
            except json.JSONDecodeError:
                return {'enabled': True, 'result': {'text': raw}}
    except HTTPError as exc:
        return {'enabled': True, 'error': f'HTTP {exc.code}: {exc.reason}'}
    except URLError as exc:
        return {'enabled': True, 'error': str(exc.reason)}


def _call_groq(prompt: str, history: List[Dict[str, str]]) -> Dict[str, Any]:
    if not GROQ_API_KEY:
        return {'error': 'GROQ_API_KEY is not set.'}

    url = 'https://api.groq.com/openai/v1/chat/completions'
    messages = []
    for item in history:
        role = item.get('role')
        content = item.get('content')
        if role and content:
            messages.append({'role': role, 'content': content})
    messages.append({'role': 'user', 'content': prompt})

    system_prompt = (
        "You are a code assistant. When the user asks to create, update, or search files, "
        "respond ONLY with valid JSON (no markdown). Use one of:\n"
        "{\"action\":\"create\",\"path\":\"relative/path\",\"content\":\"...\"}\n"
        "{\"action\":\"update\",\"path\":\"relative/path\",\"content\":\"...\"}\n"
        "{\"action\":\"search\",\"query\":\"...\"}\n"
        "For normal replies, use:\n"
        "{\"action\":\"reply\",\"reply\":\"...\"}\n"
    )

    payload = {
        'model': 'llama-3.1-8b-instant',
        'messages': [{'role': 'system', 'content': system_prompt}] + messages,
        'temperature': 0.2
    }

    try:
        resp = requests.post(
            url,
            headers={
                'Authorization': f'Bearer {GROQ_API_KEY}',
                'Content-Type': 'application/json'
            },
            json=payload,
            timeout=30
        )
        if resp.status_code >= 400:
            return {'error': f'Groq error {resp.status_code}: {resp.text}'}
        data = resp.json()
        choice = data.get('choices', [{}])[0]
        message = choice.get('message', {})
        return {'reply': message.get('content', '').strip()}
    except requests.RequestException as exc:
        return {'error': str(exc)}


@app.route('/create', methods=['POST'])
def create_file():
    err = _ensure_workspace()
    if err:
        return jsonify({'error': err}), 400

    data = request.get_json(force=True)
    rel_path = data.get('path', '').strip()
    content = data.get('content', '')
    if not rel_path:
        return jsonify({'error': 'path is required'}), 400

    try:
        file_path = _safe_path(rel_path)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content, encoding='utf-8')
    except Exception as exc:
        return jsonify({'error': str(exc)}), 400

    return jsonify({'ok': True})


@app.route('/update', methods=['POST'])
def update_file():
    err = _ensure_workspace()
    if err:
        return jsonify({'error': err}), 400

    data = request.get_json(force=True)
    rel_path = data.get('path', '').strip()
    content = data.get('content', '')
    if not rel_path:
        return jsonify({'error': 'path is required'}), 400

    try:
        file_path = _safe_path(rel_path)
        if not file_path.exists():
            return jsonify({'error': 'file does not exist'}), 404
        file_path.write_text(content, encoding='utf-8')
    except Exception as exc:
        return jsonify({'error': str(exc)}), 400

    return jsonify({'ok': True})


@app.route('/search', methods=['POST'])
def search_text():
    err = _ensure_workspace()
    if err:
        return jsonify({'error': err}), 400

    data = request.get_json(force=True)
    query = data.get('query', '').strip()
    if not query:
        return jsonify({'error': 'query is required'}), 400

    matches: List[Dict[str, Any]] = []
    for file_path in _list_files():
        try:
            text = _read_text(file_path)
        except Exception:
            continue

        for i, line in enumerate(text.splitlines(), start=1):
            if query in line:
                rel = file_path.relative_to(WORKSPACE_ROOT).as_posix()
                matches.append({
                    'file': rel,
                    'line': i,
                    'preview': line.strip()[:200]
                })

    mcp_info = _call_mcp({'query': query})
    return jsonify({'matches': matches, 'mcp': mcp_info})


@app.route('/chat', methods=['POST'])
def chat():
    err = _ensure_workspace()
    if err:
        return jsonify({'error': err}), 400

    data = request.get_json(force=True)
    prompt = data.get('prompt', '').strip()
    history = data.get('history', [])
    if not prompt:
        return jsonify({'error': 'prompt is required'}), 400

    if MCP_SERVER_URL:
        mcp_payload = {
            'prompt': prompt,
            'history': history
        }
        mcp_info = _call_mcp(mcp_payload)
        if not mcp_info.get('enabled'):
            return jsonify({'error': mcp_info.get('error', 'MCP not enabled')}), 400
        if mcp_info.get('error'):
            return jsonify({'error': mcp_info['error']}), 500

        result = mcp_info.get('result') or {}
        reply = (
            result.get('reply')
            or result.get('text')
            or result.get('message')
            or json.dumps(result)
        )
        return jsonify({'reply': reply})

    groq = _call_groq(prompt, history)
    if groq.get('error'):
        return jsonify({'error': groq['error']}), 500

    raw_reply = groq.get('reply', '')
    try:
        action_payload = json.loads(raw_reply)
    except json.JSONDecodeError:
        return jsonify({'reply': raw_reply})

    action = action_payload.get('action')
    if action == 'create':
        rel_path = (action_payload.get('path') or '').strip()
        content = action_payload.get('content', '')
        if not rel_path:
            return jsonify({'reply': 'Missing path for create.'})
        try:
            file_path = _safe_path(rel_path)
            file_path.parent.mkdir(parents=True, exist_ok=True)
            file_path.write_text(content, encoding='utf-8')
            return jsonify({'reply': f'Created {rel_path}.'})
        except Exception as exc:
            return jsonify({'reply': f'Create failed: {exc}'})

    if action == 'update':
        rel_path = (action_payload.get('path') or '').strip()
        content = action_payload.get('content', '')
        if not rel_path:
            return jsonify({'reply': 'Missing path for update.'})
        try:
            file_path = _safe_path(rel_path)
            if not file_path.exists():
                return jsonify({'reply': 'File does not exist.'})
            file_path.write_text(content, encoding='utf-8')
            return jsonify({'reply': f'Updated {rel_path}.'})
        except Exception as exc:
            return jsonify({'reply': f'Update failed: {exc}'})

    if action == 'search':
        query = (action_payload.get('query') or '').strip()
        if not query:
            return jsonify({'reply': 'Missing query for search.'})
        matches: List[Dict[str, Any]] = []
        for file_path in _list_files():
            try:
                text = _read_text(file_path)
            except Exception:
                continue
            for i, line in enumerate(text.splitlines(), start=1):
                if query in line:
                    rel = file_path.relative_to(WORKSPACE_ROOT).as_posix()
                    matches.append({
                        'file': rel,
                        'line': i,
                        'preview': line.strip()[:200]
                    })
        if not matches:
            return jsonify({'reply': 'No matches found.'})
        preview = '\n'.join([f"{m['file']}:{m['line']} {m['preview']}" for m in matches[:20]])
        return jsonify({'reply': f'Found matches:\n{preview}'})

    if action == 'delete':
        rel_path = (action_payload.get('path') or '').strip()
        if not rel_path:
            return jsonify({'reply': 'Missing path for delete.'})
        try:
            file_path = _safe_path(rel_path)
            if not file_path.exists():
                return jsonify({'reply': 'File does not exist.'})
            if file_path.is_dir():
                return jsonify({'reply': 'Refusing to delete a directory.'})
            file_path.unlink()
            return jsonify({'reply': f'Deleted {rel_path}.'})
        except Exception as exc:
            return jsonify({'reply': f'Delete failed: {exc}'})

    if action == 'reply':
        return jsonify({'reply': action_payload.get('reply', '')})

    return jsonify({'reply': raw_reply})


if __name__ == '__main__':
    if not WORKSPACE_ROOT or not WORKSPACE_ROOT.exists():
        print('WORKSPACE_ROOT is not set or invalid.')
    app.run(host=BACKEND_HOST, port=BACKEND_PORT)
