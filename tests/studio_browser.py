"""Run against a local, demo-only database. Screenshots never use private shows."""
from playwright.sync_api import sync_playwright
import os
with sync_playwright() as p:
    b=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH'),args=['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream'])
    for width,height,label in [(1320,930,'desktop'),(412,892,'mobile')]:
        page=b.new_page(viewport=dict(width=width,height=height))
        page.on('pageerror',lambda e:print('ERROR',e))
        page.set_default_timeout(6000)
        page.goto('http://127.0.0.1:8317/studio.html')
        page.wait_for_selector('#line b')
        assert page.locator('#show option').all_text_contents()==['The Last Lantern']
        assert 'seven years' in page.inner_text('#line')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.screenshot(path=f'docs/{label}.png',full_page=True)
        role = page.input_value('#role')
        page.click('[data-mode="Listen"]')
        page.reload()
        page.wait_for_selector('[data-mode="Listen"][aria-pressed="true"]')
        assert page.input_value('#role') == role
        for _ in range(20):
            if page.is_visible('#line.highlighted'):
                break
            page.click('#next')
        assert 'seven years' in page.inner_text('#line.highlighted')
        assert not page.inner_text('#cue')
        page.click('[data-mode="Read"]')
        page.select_option('#scene',index=1)
        selected=page.input_value('#scene')
        page.reload()
        page.wait_for_selector('#line b')
        assert page.input_value('#scene')==selected
        page.select_option('#scene',index=0)
        page.click('#lineStyle summary')
        cue_size = page.locator('#cue').evaluate('el => getComputedStyle(el).fontSize')
        page.select_option('#lineSize', '2')
        page.select_option('#lineWeight', '400')
        assert page.locator('#cue').evaluate('el => getComputedStyle(el).fontSize') == cue_size
        page.reload()
        page.wait_for_selector('#line b')
        assert page.input_value('#lineSize') == '2'
        assert page.locator('#line').evaluate('el => getComputedStyle(el).fontWeight') == '400'
        page.get_by_text('Microphone & playback', exact=True).click()
        page.click('#check')
        page.wait_for_function("document.querySelector('#check').textContent==='End test'")
        page.wait_for_function("document.querySelector('meter').value>0")
        page.click('#check')
        page.select_option('#response','type')
        page.click('[data-mode="Run"]')
        page.select_option('#role','OTIS')
        page.click('#go')
        page.fill('#typed','line')
        page.press('#typed','Enter')
        page.wait_for_function("document.querySelector('#line').innerText.includes('At midnight')")
        page.click('#stop')
        page.click('#go')
        page.fill('#typed','At midnight the new lamp takes over. You get to turn the old one off.')
        page.press('#typed','Enter')
        page.wait_for_function("document.querySelector('#count').innerText.startsWith('2 /') || document.querySelector('#count').innerText.startsWith('3 /')")
        page.click('#stop')
        page.click('[data-mode="Drill"]')
        page.click('#go')
        page.wait_for_function("document.querySelector('#status').textContent==='Your turn'")
        page.click('#stop')
        page.click('#next')
        assert page.inner_text('#count').startswith('2 /')
        page.close()
        print(label,'passed')
    b.close()
