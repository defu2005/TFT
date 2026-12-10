import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'tft-sim/scripts'))
from hud_policy import action_name, hud_input, pick

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = b'com.riotgames.league.teamfighttacticsvn/'
CENTERS = (1000, 1307, 1615, 1920, 2230)
CHECKPOINT = 'b5c6ff237932ccdfc113b76deeab458cefbfc65efc6f4daba9e6e28caf8a20aa'


def mount(path):
    drive, rest = path.as_posix().split(':', 1)
    return '/mnt/' + drive.lower() + rest

def adb(args, *command):
    return subprocess.check_output([args.adb, '-s', args.serial, *command], timeout=8)

def observe(args, name):
    started = time.monotonic()
    top = adb(args, 'shell', 'dumpsys', 'activity', 'activities')
    if not any(PACKAGE in row for row in top.splitlines() if b'topResumedActivity' in row):
        raise ValueError('TFT Mobile has lost foreground')
    data = adb(args, 'exec-out', 'screencap', '-p')
    path = args.output / (name + '.png')
    path.write_bytes(data)
    with Image.open(io.BytesIO(data)) as image:
        if image.size != (2400, 1080):
            raise ValueError('unexpected resolution')
        rgb = np.asarray(image.convert('RGB'), dtype=np.int16)
        gray = np.asarray(image.convert('L'))
    hud = json.loads(subprocess.check_output(['wsl', '-d', args.wsl_distro, '--', 'python3',
        mount(Path(__file__).with_name('read.py')), mount(path), mount(args.profile)
    ], cwd=ROOT, timeout=10))
    level_text = hud['levelText'][0]
    xp_text = hud['xpText'][0]
    stage_text = hud['stageText'][0]
    observation = dict(name=name, sha256=hashlib.sha256(data).hexdigest(),
                       gold=hud.get('gold'), level=level_text, xp=xp_text, stage=stage_text,
                       latency_ms=round(1000 * (time.monotonic() - started)))
    if (not hud.get('hudDetected') or hud.get('gold') is None or stage_text != '1-1'
            or not re.fullmatch(r'[1-9]|1[0-2]', level_text)
            or not re.fullmatch(r'[0-9]{1,2}/[0-9]{1,3}', xp_text)):
        raise ValueError(f'unverified HUD {observation}')
    for key, minimum in [('levelText', 55), ('xpText', 55), ('stageText', 55)]:
        if hud[key][1] < minimum:
            raise ValueError(f'weak OCR {key}: {hud[key]}')
    cards = []
    for card, x in zip(hud['shopSlots'], CENTERS):
        if card and card.get('id') and isinstance(card.get('price'), int):
            cards.append((card['id'], card['price']))
        elif np.percentile(gray[100:320, x-92:x+92], 90) < 40:
            cards.append((None, None))
        else:
            raise ValueError('unreadable shop slot')
    # Restrict full-health bar geometry to this stationary solo planning scene.
    r, g, b = rgb.transpose(2, 0, 1)
    mask = (g >= 135) & (g-r >= 60) & (g-b >= 28)
    anchors = []
    for y in range(505, 950):
        diff = np.diff(np.r_[False, mask[y, 450:1840], False].astype(np.int8))
        for x, end in zip(np.flatnonzero(diff == 1), np.flatnonzero(diff == -1)):
            x = int(x)
            if 79 <= end-x <= 91 and not any(abs(y-yy)<12 and abs(x-xx)<16 for xx, yy in anchors):
                anchors.append((x, y))
    board = sum(y < 850 for x,y in anchors)
    bench = len(anchors) - board
    if board != 1 or bench > 4:
        raise ValueError(f'unsupported roster in calibration scene: {anchors}')
    return dict(observation, cards=cards, board=board, bench=bench)

def dispatch(args, first, model):
    ids, prices = zip(*first['cards'])
    choices = set()
    for hp in range(1, 101):
        x, legal = hud_input(first['gold'],hp,int(first['level']),int(first['xp'].split('/')[0]),
            first['board'],first['bench'],prices,list(ids),shared=True,roll_cost=None)
        choices.add(pick(model['w'],model['v'],x,legal))
    if len(choices) != 1:
        raise ValueError('checkpoint needs more observed information for a unique decision')
    action = next(iter(choices))
    if action == 0:
        return dict(action='hold', first=first)
    if not 3 <= action <= 7:
        raise ValueError(f'action outside this test: {action_name(action)}')
    if not args.dispatch_pve:
        return dict(action=action_name(action), observed=first, executed=False)
    slot = action - 3
    pre = observe(args, first['name'] + '-refresh')
    keys = ('gold','level','xp','stage','cards','board','bench')
    if any(first[k] != pre[k] for k in keys):
        raise ValueError('HUD changed during decision')
    adb(args, 'shell', 'input', 'tap', str(CENTERS[slot]), '220')
    time.sleep(.45)
    post = observe(args, first['name'] + '-receipt')
    pass_receipt = (pre['stage'] == post['stage'] and pre['gold'] - prices[slot] == post['gold']
                    and post['cards'][slot][0] is None and pre['bench'] + 1 == post['bench'])
    return dict(action=action_name(action), unit=ids[slot], confirmed=pass_receipt, before=pre, after=post)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('adb')
    parser.add_argument('output', type=Path)
    parser.add_argument('--serial', required=True)
    parser.add_argument('--profile', type=Path, default=Path(__file__).with_name('redmi-k40g-2400x1080.json'))
    parser.add_argument('--wsl-distro', default='Ubuntu-24.04')
    parser.add_argument('--dispatch-pve', action='store_true',
                        help='send purchases only after manually verifying the solo calibration scene')
    args = parser.parse_args()
    args.output = args.output.resolve()
    args.profile = args.profile.resolve()
    args.output.mkdir(parents=True, exist_ok=True)
    model_path = Path(os.environ['LOCALAPPDATA']) / 'tft-coach/hud-shared-v1/hud-student-aggregated.npz'
    if hashlib.sha256(model_path.read_bytes()).hexdigest() != CHECKPOINT:
        raise ValueError('wrong checkpoint')
    with np.load(model_path, allow_pickle=False) as model, (args.output/'events.jsonl').open('x') as log:
        for i in range(3):
            result = dispatch(args, observe(args, f'tick-{i}'), model)
            print(json.dumps(result), file=log, flush=True)
            print(json.dumps(result), flush=True)
            if not result.get('confirmed'):
                break

if __name__ == '__main__':
    main()
