"""Clone-17 doi chieu clone-43 va thay v4, tren MOT checkpoint (muc 63-65 cua advisor).

Engine: checkout TFT_GOAT_SRC (commit d5358e9 + hai patch trong
tft-sim/patches; diff sha256 14110ce07876d2bb9aad60538a2a06f4d687f1664783ee3b6ff938b37cddb341).
Danh tinh tft-sim: commit 7a04b34eab. Guard EQUIP bat. Du lieu huan luyen: sau file w6
(uni3, mask, action), 358.188 dong, thu tren engine nay.

Huan luyen: giong bc_train.train va bc_v4.py (40 epoch, seed 0, Adam lr 1e-3, batch 4096).
Khac o cho: chuan hoa tai cho theo chunk (khong them ban sao float32 lon); mu, sd tinh bang
hai luot float64 theo chunk. Luu checkpoint theo epoch (state, Adam, trang thai generator,
mu, sd, so dong) ghi qua file .tmp roi os.replace; khong ghi de, khong xoa. Khi khoi dong
lai, nap epoch cao nhat, kiem mu/sd/so dong roi chay tiep. Checkpoint cuoi chi ghi khi xong
epoch cuoi. RSS do duoc o lan chay dau: dinh ~604 MB (muc 65). Noi tiep khong dung RNG toan
cuc: MaskedMLP khong co dropout, nen chi can trang thai bo sinh hoan vi (g) de khop tung bit.
Kiem noi: --subset 20000 --epochs 4 chay thang so voi --stop-after 2 roi chay lai, so sanh
tensor state (khong so sanh file, vi zip co the khac byte).

Ba nhanh, cung checkpoint, cung seed:
- A: clone-43, mask day du.
- B: clone-17, mask AND {0-7, 17-25}. Mask-17 rong: argmax tren mask day du (dem bi ep).
- C: clone-17. Mask-17 rong: chon ngau nhien deu tren mask day du, bang rng cua ghe
  (random.Random do play() tao, seed*100+i).
- Doi thu: thay v4 (make_aug_rule). play() tu chia ghe bang seat_groups, giong play_v4.py.

Quy tac:
- Pha 1: chay A tren moi seed. Neu n >= 2 va CI95 cua (A - thay) nam hoan toan duong, dung:
  khong chay B va C. Neu n < 2 (thu khoi), chay ca ba va gan status "smoke".
- Pha 2: chay B va C tren cung seed. Hieu ghep cap B - A va C - B theo seed.
- Dau: diff = hang trung binh nhanh - hang trung binh thay. Hang thap la tot. Am = nhanh nhinh hon.
- CI dung 1,96 * se (n >= 2). Khong dung nguong co dinh.
- JSONL nối tiếp: khi chay lai, bo qua cap (seed, nhanh) da co, chi khi moi dong co cung allow va ckpt_sha256 voi checkpoint dang nap (_check_resume); lech thi dung va bao loi.
- Nguong RAM (muc 65): khoi dong 2.750 MB; watchdog ben ngoai ngat khi RAM trong < 2.048 MB.
  Nguong cho luot 100 seed = 2.048 + RSS do o thu khoi + 100.

Chay (PYTHONPATH = tft-sim/src;tft-sim/scripts;<TFT_GOAT_SRC>; TFT_GOAT_SRC la thu muc src cua engine; TFT_M4_W6_GLOB la mau glob toi cac file w6):
  python clone17_eval.py OUT_DIR LO HI --train-only [--epochs 40] [--subset N] [--stop-after K]
  python clone17_eval.py OUT_DIR LO HI --ckpt PATH                  # chi danh gia, nap ckpt
Ghi: OUT_DIR/ep/epNN.pt (theo epoch), OUT_DIR/clone43_epNN_seed0.pt (cuoi),
OUT_DIR/clone17_seeds.jsonl (tung lobby, flush), OUT_DIR/clone17_results.json (cuoi).
Dem so lan bi ep (forced) chi tinh trong tien trinh hien tai; lobby da co trong JSONL khong dem lai.
"""
import glob
import hashlib
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np
import torch
from torch import nn

torch.set_num_threads(1)

LIVE17 = np.zeros(43, dtype=bool)
LIVE17[0:8] = True
LIVE17[17:26] = True
# Nhom hanh dong them vao Live-17 trong thi nghiem go nhom (muc 69). REROLL_AUGMENT (42) de ngoai.
ALLOW_GROUPS = {"SELL_BENCH": list(range(8, 17)), "BENCH_BOARD": list(range(26, 35)),
                "EQUIP": [35], "PICK": list(range(36, 42))}


def _allowed(names):
    m = LIVE17.copy()
    for n in names:
        m[ALLOW_GROUPS[n]] = True
    return m
W6_GLOB = os.environ.get("TFT_M4_W6_GLOB", "m4bench_w6_w*.npz")
BC_V4_JSON = Path(__file__).resolve().parents[1] / "results" / "fixed" / "real" / "bc_v4.json"
N_FEAT = 185
CHUNK = 32768
ENGINE = {
    "engine_src": os.environ.get("TFT_GOAT_SRC", ""),
    "engine_commit": "d5358e9 + tft-sim/patches/tft-goat-inventory.patch + tft-goat-shop-tier.patch",
    "engine_diff_sha256": "14110ce07876d2bb9aad60538a2a06f4d687f1664783ee3b6ff938b37cddb341",
    "tft_sim_commit": "7a04b34eab",
    "equip_guard": True,
}


def _arg(args, name, default=None):
    return args[args.index(name) + 1] if name in args else default


def _load_w6(limit=None):
    files = sorted(glob.glob(W6_GLOB))
    if not files:
        raise SystemExit("khong thay file w6")
    sizes = [int(np.load(f)["action"].shape[0]) for f in files]
    total = sum(sizes)
    N = min(total, limit) if limit else total
    X = np.empty((N, N_FEAT), dtype=np.float32)
    M = np.empty((N, 43), dtype=bool)
    y = np.empty((N,), dtype=np.int64)
    off = 0
    for f, n_all in zip(files, sizes):
        if off >= N:
            break
        n = min(n_all, N - off)
        z = np.load(f)
        u = z["uni3"][:n]
        assert u.shape == (n, N_FEAT), (f, u.shape)
        X[off:off + n] = u
        M[off:off + n] = z["mask"][:n]
        y[off:off + n] = z["action"][:n]
        off += n
    return X, M, y, len(files)


def _norm_stats(X):
    n = X.shape[0]
    mu = np.zeros(X.shape[1], dtype=np.float64)
    for i in range(0, n, CHUNK):
        mu += X[i:i + CHUNK].sum(axis=0, dtype=np.float64)
    mu /= n
    var = np.zeros_like(mu)
    for i in range(0, n, CHUNK):
        d = X[i:i + CHUNK].astype(np.float64) - mu
        var += (d * d).sum(axis=0)
    sd = np.sqrt(var / n)
    sd = np.where(sd < 1e-6, 1.0, sd)
    return mu.astype(np.float32), sd.astype(np.float32)


def _save_atomic(obj, final: Path):
    if final.exists():
        raise FileExistsError(f"khong ghi de: {final}")
    tmp = final.with_suffix(final.suffix + ".tmp")
    torch.save(obj, tmp)
    os.replace(tmp, final)


def _train(X, M, y, epochs, ep_dir: Path, stop_after=None, seed=0, lr=1e-3, batch=4096):
    from tft_sim.bc_train import MaskedMLP

    ep_dir.mkdir(parents=True, exist_ok=True)
    torch.manual_seed(seed)
    mu, sd = _norm_stats(X)
    for i in range(0, X.shape[0], CHUNK):  # chuan hoa tai cho
        block = X[i:i + CHUNK]
        block -= mu
        block /= sd
    Xt = torch.from_numpy(X)
    Mt = torch.from_numpy(M)
    yt = torch.from_numpy(y)
    model = MaskedMLP(X.shape[1])
    model.norm = (mu, sd)
    opt = torch.optim.Adam(model.parameters(), lr=lr)
    g = torch.Generator().manual_seed(seed)
    start = 0
    saved = sorted(ep_dir.glob("ep*.pt"))
    if saved:
        ck = torch.load(saved[-1], weights_only=False, map_location="cpu")
        assert ck["rows"] == X.shape[0] and ck["in_dim"] == X.shape[1], "so dong/dac trung khong khop"
        assert np.array_equal(ck["mu"], mu) and np.array_equal(ck["sd"], sd), "mu/sd khong khop"
        model.load_state_dict(ck["state"])
        opt.load_state_dict(ck["opt"])
        g.set_state(ck["gen"])
        start = ck["epoch"] + 1
        print(f"resume tu {saved[-1].name} (epoch {ck['epoch']} xong)", flush=True)
    n = len(yt)
    last = start - 1
    for ep in range(start, epochs):
        perm = torch.randperm(n, generator=g)
        tot = 0.0
        for i in range(0, n, batch):
            idx = perm[i:i + batch]
            opt.zero_grad()
            loss = nn.functional.cross_entropy(model(Xt[idx], Mt[idx]), yt[idx])
            loss.backward()
            opt.step()
            tot += float(loss.detach()) * len(idx)
        print(f"epoch {ep} loss {tot / n:.4f}", flush=True)
        _save_atomic({"state": model.state_dict(), "opt": opt.state_dict(), "gen": g.get_state(),
                      "mu": mu, "sd": sd, "rows": n, "in_dim": X.shape[1], "epoch": ep},
                     ep_dir / f"ep{ep:02d}.pt")
        last = ep
        if stop_after is not None and ep >= stop_after:
            print(f"dung sau epoch {ep} (--stop-after)", flush=True)
            break
    return model, mu, sd, last


def _save_final(model, mu, sd, out: Path, epochs):
    path = out / f"clone43_ep{epochs}_seed0.pt"
    _save_atomic({"state": model.state_dict(), "mu": mu, "sd": sd,
                  "in_dim": N_FEAT, "epochs": epochs, "seed": 0}, path)
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def _load(path):
    from tft_sim.bc_train import MaskedMLP

    ck = torch.load(path, weights_only=False, map_location="cpu")
    model = MaskedMLP(ck["in_dim"])
    model.load_state_dict(ck["state"])
    sha = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    return model, ck["mu"], ck["sd"], sha, ck


def _policy(model, mu, sd, branch, counter, allowed=LIVE17):
    from tft_sim.features_v4 import universal_features_v4

    @torch.no_grad()
    def pol(env_, agent, obs, mask, rng):
        mask = np.asarray(mask, dtype=bool)
        if branch == "A":
            use = mask
        else:
            use = mask & allowed
            if not use.any():
                counter[branch] = counter.get(branch, 0) + 1
                if branch == "C":
                    idx = np.flatnonzero(mask)
                    u = float(rng.random())
                    return int(idx[min(int(u * idx.size), idx.size - 1)])
                use = mask
        x = universal_features_v4(obs, env_, agent)
        xt = torch.from_numpy(((x - mu) / sd).astype(np.float32))[None]
        mt = torch.from_numpy(np.asarray(use, dtype=bool))[None]
        return int(torch.argmax(model(xt, mt), dim=1).item())

    return pol


def _summ(vals):
    n = len(vals)
    mean = sum(vals) / n
    if n < 2:
        return {"n": n, "diff_mean": round(mean, 4), "sd": None, "ci95": None}
    var = sum((d - mean) ** 2 for d in vals) / (n - 1)
    se = math.sqrt(var / n)
    return {"n": n, "diff_mean": round(mean, 4), "sd": round(math.sqrt(var), 4),
            "ci95": [round(mean - 1.96 * se, 4), round(mean + 1.96 * se, 4)]}


def _read_rows(path: Path):
    rows = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:  # dong do dang ghi khi bi ngat
                continue
    return rows


def _read_jsonl(path: Path):
    return {(r["seed"], r["branch"]): r for r in _read_rows(path)}


def _check_resume(rows, sha, allow_tag):
    """Tu choi tiep tuc JSONL co dong cua checkpoint hoac bien the khac.

    Kiem moi dong doc duoc, ke ca dong sau bi ghi de cung khoa (seed, nhanh): neu chi kiem
    ban ghi cuoi thi dong cu lech hash van lot qua. Dong thieu ckpt_sha256 cung bi tu choi.
    Dong thieu truong allow cung bi tu choi, ke ca khi allow_tag rong (truoc day lot qua vi
    r.get("allow", "") thay cho gia tri rong).
    Kiem tra chay truoc khi ghi them dong, nen JSONL khong bi tron them.
    """
    missing_allow = sum(1 for r in rows if "allow" not in r)
    if missing_allow:  # khong xac minh duoc bien the cua dong nay
        raise SystemExit(f"JSONL co {missing_allow} dong thieu truong allow; khong xac minh duoc bien the; dung thu muc khac")
    mixed_allow = {r["allow"] for r in rows} - {allow_tag}
    if mixed_allow:  # khong tron cac bien the vao mot JSONL (muc 69 diem 2)
        raise SystemExit(f"JSONL co allow khac {sorted(mixed_allow)}; dung thu muc khac cho bien the {allow_tag!r}")
    mixed_sha = {str(r.get("ckpt_sha256")) for r in rows} - {sha}
    if mixed_sha:  # run() tai dung ket qua cu: phai chan khi checkpoint doi
        raise SystemExit(f"JSONL co ckpt_sha256 khac {sorted(mixed_sha)}; dung thu muc khac cho checkpoint {sha[:8]}")


def _bc_v4_ref():
    try:
        d = json.loads(BC_V4_JSON.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return {"train_rows": d["train_rows"], "test_rows": d["test_rows"], "epochs": d["epochs"],
            "overall_by_seed": {k: v["overall"] for k, v in d["seeds"].items()},
            "note": "tham chieu; clone-17 va clone-43 o day chua do do khop theo loai"}


def _cdragon_info():
    p = os.environ.get("TFT_CDRAGON_JSON")
    if not p or not Path(p).exists():
        return {"path": p, "sha256": None}
    return {"path": p, "sha256": hashlib.sha256(Path(p).read_bytes()).hexdigest()}


def _jsonl_summary(done, seeds):
    out = {}
    for b in ("A", "B", "C"):
        recs = [done[(s, b)] for s in seeds if (s, b) in done]
        out[b] = {"lobbies": len(recs),
                  "forced_sum": sum(int(r.get("forced_this_lobby", 0)) for r in recs),
                  "lobbies_diff_eq_4": sum(1 for r in recs if r["diff"] == 4.0)}
    return out


def main():
    args = sys.argv[1:]
    out = Path(args[0])
    lo, hi = int(args[1]), int(args[2])
    epochs = int(_arg(args, "--epochs", 40))
    subset = int(_arg(args, "--subset")) if "--subset" in args else None
    stop_after = int(_arg(args, "--stop-after")) if "--stop-after" in args else None
    out.mkdir(parents=True, exist_ok=True)

    if "--ckpt" in args:
        ckpt = Path(_arg(args, "--ckpt"))
        model, mu, sd, sha, ck = _load(ckpt)
        train_info = {"mode": "eval", "ckpt": ckpt.name, "ckpt_sha256": sha, "epochs": ck.get("epochs")}
    else:
        X, M, y, nfiles = _load_w6(subset)
        model, mu, sd, last = _train(X, M, y, epochs, out / "ep", stop_after=stop_after)
        info = {"mode": "train", "rows": int(X.shape[0]), "w6_files": nfiles, "last_epoch_saved": last,
                "epochs_target": epochs, "subset": subset, "stop_after": stop_after}
        del X, M, y
        if last == epochs - 1 and stop_after is None:
            path, sha = _save_final(model, mu, sd, out, epochs)
            info.update({"ckpt": path.name, "ckpt_sha256": sha})
            print(f"ckpt {path} sha256 {sha}", flush=True)
        else:
            print(f"ckpt cuoi chua ghi: epoch {last} / {epochs - 1}", flush=True)
        if "--train-only" in args:
            print(json.dumps(info, ensure_ascii=False, indent=2), flush=True)
            return
        if "ckpt_sha256" not in info:
            raise SystemExit("chua co checkpoint cuoi: khong danh gia tren mo hinh chua xong")
        train_info = info
        sha = info["ckpt_sha256"]
    model.eval()

    from tft_goat.engine.resolver import EngineResolver
    from tft_goat.env.tft_env import TftEnv
    from tft_sim.params import make_aug_rule
    from tft_sim.real_content import build_real
    from tft_sim.tftgoat import play

    env = TftEnv(set_content=build_real("TFTSet17"), resolver=EngineResolver())
    teacher = make_aug_rule()
    counter = {}
    allow_names = [n for n in _arg(args, "--allow", "").split(",") if n]
    bad_names = [n for n in allow_names if n not in ALLOW_GROUPS]
    if bad_names:
        raise SystemExit(f"--allow khong hop le: {bad_names}")
    allow_tag = ",".join(sorted(allow_names))
    allowed = _allowed(allow_names)
    skip_c = "--skip-c" in args
    pols = {b: _policy(model, mu, sd, b, counter, allowed) for b in ("A", "B", "C")}
    seeds = list(range(lo, hi))
    jsonl = out / "clone17_seeds.jsonl"
    rows = _read_rows(jsonl)  # mot lan doc: kiem va dung cung tap dong
    _check_resume(rows, sha, allow_tag)
    done = {(r["seed"], r["branch"]): r for r in rows}
    log = open(jsonl, "a", encoding="utf-8")

    def run(branch, s):
        if (s, branch) in done:
            return done[(s, branch)]["diff"]
        before = counter.get(branch, 0)
        t0 = time.perf_counter()
        lob = play(env, s, pols[branch], teacher)
        sec = time.perf_counter() - t0
        d = float(np.mean(lob.placements_a) - np.mean(lob.placements_b))
        rec = {"seed": s, "branch": branch, "diff": d, "forced_this_lobby": counter.get(branch, 0) - before,
               "allow": allow_tag, "placements_a": [int(p) for p in lob.placements_a],
               "placements_b": [int(p) for p in lob.placements_b],
               "sec": round(sec, 3), "ckpt_sha256": sha}
        log.write(json.dumps(rec) + "\n")
        log.flush()
        done[(s, branch)] = rec
        return d

    diff_a = {s: run("A", s) for s in seeds}
    sum_a = _summ([diff_a[s] for s in seeds])
    smoke = len(seeds) < 2
    status = "smoke" if smoke else "ok"
    diff_b, diff_c = {}, {}
    no_stop = "--no-stop" in args
    if not smoke and not no_stop and sum_a["ci95"][0] > 0:
        status = "stop_after_A: CI(A - thay) nam hoan toan duong, clone-43 thua thay; khong chay B va C"
    else:
        for s in seeds:
            diff_b[s] = run("B", s)
            if not skip_c:
                diff_c[s] = run("C", s)
    log.close()

    res = {
        "status": status,
        "seeds": f"{lo}-{hi - 1}",
        "n_seeds": len(seeds),
        "engine": {**ENGINE, "cdragon": _cdragon_info()},
        "train": train_info,
        "sign": "diff = mean placement(nhanh) - mean placement(thay v4); hang thap la tot; am = nhanh nhinh hon",
        "branches": {"A": sum_a},
        "stop_rule": "tat (--no-stop)" if no_stop else "dung neu CI95(A - thay) nam hoan toan duong",
        "jsonl_summary": _jsonl_summary(done, seeds),
        "forced_mask17_empty_this_process": counter,
        "allow": allow_tag,
        "allowed_actions": [int(i) for i in np.flatnonzero(allowed)],
        "skip_c": skip_c,
        "bc_v4_ref": _bc_v4_ref(),
    }
    if status in ("ok", "smoke"):
        res["branches"]["B"] = _summ([diff_b[s] for s in seeds])
        if not skip_c:
            res["branches"]["C"] = _summ([diff_c[s] for s in seeds])
        if not smoke:
            res["paired_B_minus_A"] = _summ([diff_b[s] - diff_a[s] for s in seeds])
            if not skip_c:
                res["paired_C_minus_B"] = _summ([diff_c[s] - diff_b[s] for s in seeds])
    (out / "clone17_results.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    from tft_sim.equip_guard import install_equip_guard  # chan EQUIP vo tac dung (M3)

    install_equip_guard()
    main()
