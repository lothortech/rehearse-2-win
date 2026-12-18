"""Browser regressions against an isolated database. Run: python tests/browser_selection.py"""
import os
import socket
import subprocess
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(prefix='linelearner-browser-') as tmp:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        env = dict(os.environ, LINELEARNER_DB_PATH=str(Path(tmp) / 'test.db'))
        proc = subprocess.Popen([str(ROOT / '.venv/bin/python'), '-m', 'uvicorn', 'app:app', '--host', '127.0.0.1', '--port', str(port)], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True, executable_path=os.environ.get('CHROMIUM_PATH'))
                page = browser.new_page(viewport={'width': 780, 'height': 600})
                url = f'http://127.0.0.1:{port}'
                for attempt in range(100):
                    try:
                        page.goto(url, wait_until='load', timeout=2000)
                        break
                    except Exception:
                        if proc.poll() is not None or attempt == 99:
                            raise
                        time.sleep(.1)
                page.wait_for_selector('#scriptSelect option', state='attached')
                script_urls = page.locator('script[src]').evaluate_all('(nodes) => nodes.map(n => n.getAttribute("src"))')
                assert all('?' in url for url in script_urls), 'frontend scripts need cache-busting URLs'
                page.click('[data-tab="builder"]')
                page.click('#builderCreatePanel summary')
                page.fill('#builderCreate [name=title]', 'Browser test script')
                page.fill('#builderCreate [name=cast]', 'ALICE')
                page.fill('#builderCreate [name=scenes]', 'First\nSecond')
                page.click('#builderCreate button')
                page.get_by_text('Script created.', exact=True).wait_for()
                assert page.locator('#scriptSelect option:checked').inner_text().startswith('Browser test script')
                page.reload()
                page.wait_for_selector('#scriptSelect option', state='attached')
                page.wait_for_timeout(500)
                assert page.locator('#scriptSelect option:checked').inner_text().startswith('Browser test script'), 'refresh did not restore selected script'
                print('PASS selected script survives refresh')
                page.click('[data-tab="builder"]')
                page.select_option('#builderAddLine [name=character]', label='ALICE')
                page.fill('#builderAddLine [name=text]', 'First scene line')
                page.click('#builderAddLine button')
                page.get_by_text('Line added.', exact=True).wait_for()
                scene_options = page.locator('#builderScene option').all()
                first, second = [opt.get_attribute('value') for opt in scene_options]
                page.locator('#sceneList [data-scene]').nth(1).click()
                assert page.locator('#builderScene').input_value() == second
                assert page.locator('#builderSceneHeading').inner_text() == 'Editing scene: Second'
                assert 'No lines in this scene yet.' in page.locator('#builderLines').inner_text()
                assert 'Nothing in range.' in page.locator('#ticker').inner_text(), 'empty scene retained previous rehearsal range'
                page.select_option('#builderScene', first)
                assert 'First scene line' in page.locator('#builderLines').inner_text()
                assert page.locator(f'#sceneList [data-scene="{first}"]').evaluate('(el) => el.classList.contains("selected")')
                assert 'First scene line' in page.locator('#ticker').inner_text(), 'builder dropdown did not update rehearsal range'
                page.select_option('#builderScene', second)
                page.select_option('#builderAddLine [name=character]', label='ALICE')
                page.fill('#builderAddLine [name=text]', 'Second scene line')
                page.click('#builderAddLine button')
                page.get_by_text('Line added.', exact=True).wait_for()
                assert 'Second scene line' in page.locator('#ticker').inner_text(), 'rehearsal range not refreshed after adding to empty scene'
                page.locator('#sceneList [data-scene]').first.click()
                page.locator('#sceneList [data-scene]').nth(1).click()
                page.locator('#builderLines [data-action=edit]').click()
                page.fill('#builderLines textarea[name=text]', 'Edited second line')
                page.locator('#builderLines .builder-edit button').first.click()
                page.get_by_text('Line saved.', exact=True).wait_for()
                assert 'Edited second line' in page.locator('#builderLines').inner_text()
                page.fill('#builderAddLine [name=text]', 'Another line')
                page.click('#builderAddLine button')
                page.wait_for_function("document.querySelectorAll('#builderLines .builder-line').length === 2")
                page.locator('#builderLines [data-action=up]').nth(1).click()
                page.get_by_text('Line moved.', exact=True).wait_for()
                assert 'Another line' in page.locator('#builderLines .builder-line').first.inner_text()
                page.on('dialog', lambda dialog: dialog.accept())
                page.locator('#builderLines [data-action=delete]').first.click()
                page.get_by_text('Line deleted.', exact=True).wait_for()
                assert page.locator('#builderLines .builder-line').count() == 1
                print('PASS sidebar and Builder scene selection stay in sync; edit/move/delete')
                chosen = page.locator('#scriptSelect').input_value()
                demo = page.locator('#scriptSelect option').first.get_attribute('value')
                page.select_option('#scriptSelect', demo)
                page.wait_for_function("document.querySelector('#builderTitle').textContent.includes('The Last Lantern')")
                page.select_option('#scriptSelect', chosen)
                page.wait_for_function("document.querySelector('#builderTitle').textContent === 'Editing: Browser test script'")
                page.reload()
                page.wait_for_function("document.querySelector('#builderTitle').textContent === 'Editing: Browser test script'")
                print('PASS script dropdown changes content and persists')
                page.click('[data-tab="builder"]')
                page.click('#builderCreatePanel summary')
                page.fill('#builderCreate [name=title]', 'Empty test script')
                page.click('#builderCreate button')
                page.wait_for_function("document.querySelector('#builderTitle').textContent === 'Editing: Empty test script'")
                assert page.locator('#builderAddLine').is_hidden()
                assert 'Add a scene to start.' in page.locator('#builderLines').inner_text()
                page.fill('#builderScenes [name=titles]', 'New scene')
                page.click('#builderScenes button')
                page.wait_for_function("document.querySelector('#builderScene').options.length === 1")
                assert page.locator('#builderAddLine').is_visible()
                page.reload()
                page.wait_for_function("document.querySelector('#builderTitle').textContent === 'Editing: Empty test script'")
                page.evaluate("localStorage.setItem('linelearner.selectedScriptId', '999999999')")
                page.reload()
                page.wait_for_function("document.querySelector('#builderTitle').textContent.includes('The Last Lantern')")
                assert page.locator('#scriptSelect').input_value() == demo
                print('PASS empty script and stale preference fallback')
                browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == '__main__':
    main()
