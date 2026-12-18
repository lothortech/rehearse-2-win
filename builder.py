"""Transactional manual script builder endpoints."""
from typing import List, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel


class BuilderScript(BaseModel):
    title: str
    cast: List[str] = []
    scenes: List[str] = []


class Titles(BaseModel):
    titles: List[str]


class Character(BaseModel):
    name: str


class NewLine(BaseModel):
    character: str = ''
    text: str
    kind: Literal['dialogue', 'direction'] = 'dialogue'


class Move(BaseModel):
    direction: Literal['up', 'down']


class SceneOrder(BaseModel):
    scene_ids: List[int]


def required(value, label):
    value = value.strip()
    if not value:
        raise HTTPException(400, f'{label} cannot be empty')
    return value


def router_for(get_db):
    router = APIRouter(prefix='/api/builder')

    def script_exists(conn, sid):
        if not conn.execute('SELECT 1 FROM scripts WHERE id = ?', (sid,)).fetchone():
            raise HTTPException(404, 'Script not found')

    def normalize_lines(conn, sid):
        # Global line ordering drives rehearsal/export. Preserve order within each scene.
        rows = conn.execute('SELECT l.id FROM lines l LEFT JOIN scenes s ON s.id = l.scene_id '
                            'WHERE l.script_id = ? ORDER BY s.order_idx IS NULL, s.order_idx, l.order_idx, l.id', (sid,)).fetchall()
        conn.executemany('UPDATE lines SET order_idx = ? WHERE id = ?',
                         [(i, row['id']) for i, row in enumerate(rows)])

    def add_scenes(conn, sid, titles):
        titles = [required(t, 'Scene title') for t in titles]
        idx = conn.execute('SELECT COALESCE(MAX(order_idx), -1) + 1 FROM scenes WHERE script_id = ?', (sid,)).fetchone()[0]
        ids = []
        for title in titles:
            ids.append(conn.execute('INSERT INTO scenes (script_id, title, order_idx) VALUES (?, ?, ?)', (sid, title, idx)).lastrowid)
            idx += 1
        return ids

    @router.post('/scripts')
    def create(payload: BuilderScript):
        title = required(payload.title, 'Title')
        cast = [required(n, 'Character name').upper() for n in payload.cast]
        if len(set(cast)) != len(cast):
            raise HTTPException(400, 'Duplicate character name')
        conn = get_db()
        try:
            with conn:
                sid = conn.execute('INSERT INTO scripts (title, source) VALUES (?, ?)', (title, 'manual')).lastrowid
                conn.executemany('INSERT INTO characters (script_id, name) VALUES (?, ?)', [(sid, n) for n in cast])
                add_scenes(conn, sid, payload.scenes)
            return {'id': sid}
        finally:
            conn.close()

    @router.post('/scripts/{script_id}/scenes')
    def create_scenes(script_id: int, payload: Titles):
        conn = get_db()
        try:
            with conn:
                conn.execute('BEGIN IMMEDIATE')
                script_exists(conn, script_id)
                ids = add_scenes(conn, script_id, payload.titles)
            return {'ids': ids}
        finally:
            conn.close()

    @router.post('/scripts/{script_id}/characters')
    def create_character(script_id: int, payload: Character):
        name = required(payload.name, 'Character name').upper()
        conn = get_db()
        try:
            with conn:
                conn.execute('BEGIN IMMEDIATE')
                script_exists(conn, script_id)
                if conn.execute('SELECT 1 FROM characters WHERE script_id = ? AND name = ?', (script_id, name)).fetchone():
                    raise HTTPException(409, 'Character already exists')
                conn.execute('INSERT INTO characters (script_id, name) VALUES (?, ?)', (script_id, name))
            return {'name': name}
        finally:
            conn.close()

    @router.post('/scenes/{scene_id}/lines')
    def create_line(scene_id: int, payload: NewLine):
        text = required(payload.text, 'Line text')
        name = payload.character.strip().upper()
        conn = get_db()
        try:
            with conn:
                conn.execute('BEGIN IMMEDIATE')
                scene = conn.execute('SELECT * FROM scenes WHERE id = ?', (scene_id,)).fetchone()
                if not scene:
                    raise HTTPException(404, 'Scene not found')
                sid = scene['script_id']
                if payload.kind == 'direction':
                    name = ''
                elif not name:
                    name = '?'
                char = conn.execute('SELECT is_me FROM characters WHERE script_id = ? AND name = ?', (sid, name)).fetchone()
                if payload.kind == 'dialogue' and name != '?' and not char:
                    raise HTTPException(400, 'Character not in cast')
                idx = conn.execute('SELECT COALESCE(MAX(order_idx), -1) + 1 FROM lines WHERE script_id = ?', (sid,)).fetchone()[0]
                lid = conn.execute('INSERT INTO lines (script_id, scene_id, character, text, kind, order_idx, is_mine) VALUES (?, ?, ?, ?, ?, ?, ?)',
                                   (sid, scene_id, name, text, payload.kind, idx, char['is_me'] if char else 0)).lastrowid
                normalize_lines(conn, sid)
            return {'id': lid}
        finally:
            conn.close()

    @router.delete('/lines/{line_id}')
    def delete_line(line_id: int):
        conn = get_db()
        try:
            with conn:
                conn.execute('BEGIN IMMEDIATE')
                row = conn.execute('SELECT script_id FROM lines WHERE id = ?', (line_id,)).fetchone()
                if not row:
                    raise HTTPException(404, 'Line not found')
                conn.execute('DELETE FROM lines WHERE id = ?', (line_id,))
                normalize_lines(conn, row['script_id'])
            # Recordings are intentionally retained; never delete files implicitly.
            return {'ok': True}
        finally:
            conn.close()

    @router.post('/lines/{line_id}/move')
    def move_line(line_id: int, payload: Move):
        conn = get_db()
        try:
            with conn:
                conn.execute('BEGIN IMMEDIATE')
                row = conn.execute('SELECT * FROM lines WHERE id = ?', (line_id,)).fetchone()
                if not row:
                    raise HTTPException(404, 'Line not found')
                rows = conn.execute('SELECT id FROM lines WHERE script_id = ? AND scene_id IS ? ORDER BY order_idx, id', (row['script_id'], row['scene_id'])).fetchall()
                ids = [r['id'] for r in rows]
                pos = ids.index(line_id)
                other = pos + (-1 if payload.direction == 'up' else 1)
                if 0 <= other < len(ids):
                    # Swap relative order without relying on globally unique indices.
                    ids[pos], ids[other] = ids[other], ids[pos]
                    slots = conn.execute('SELECT order_idx FROM lines WHERE script_id = ? AND scene_id IS ? ORDER BY order_idx, id', (row['script_id'], row['scene_id'])).fetchall()
                    conn.executemany('UPDATE lines SET order_idx = ? WHERE id = ?', [(slot['order_idx'], lid) for slot, lid in zip(slots, ids)])
                    normalize_lines(conn, row['script_id'])
            return {'ok': True}
        finally:
            conn.close()

    @router.post('/scripts/{script_id}/scenes/reorder')
    def reorder_scenes(script_id: int, payload: SceneOrder):
        conn = get_db()
        try:
            with conn:
                conn.execute('BEGIN IMMEDIATE')
                script_exists(conn, script_id)
                current = [r['id'] for r in conn.execute('SELECT id FROM scenes WHERE script_id = ?', (script_id,))]
                if len(payload.scene_ids) != len(current) or set(payload.scene_ids) != set(current):
                    raise HTTPException(400, 'scene_ids must contain every scene exactly once')
                conn.executemany('UPDATE scenes SET order_idx = ? WHERE id = ? AND script_id = ?', [(i, scene_id, script_id) for i, scene_id in enumerate(payload.scene_ids)])
                normalize_lines(conn, script_id)
            return {'ok': True}
        finally:
            conn.close()

    return router
