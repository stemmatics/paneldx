"""paneldx prevalence registry, supplements S3 and S4 (criteria.md): one Kaggle session.

Loaded and run by the notebook's starter, which has already put the Kaggle key
from the notebook secret into this process's environment and installed the
Kaggle CLI. Never runs paneldx.

Each session: restore the pass from the private datasets `paneldx-s3-work`
(the examination index; tiny) and `paneldx-s3-state` (the collected data) ->
reconcile the two (S3.9) -> list the prefix if not yet listed -> examine until
120 eligible or 9.5 hours -> when the pass is finished, A15's one retry -> save
the index, then the data. When S3 is done, S4 runs the same way in the same
session (S4.5). A session that finds both done prints ALL DONE and stops.

The index and the data are saved as two datasets, index first, because a Kaggle
session is killed at 12 h whatever it is doing: a session that runs out of time
in the (large) data upload still keeps the examination progress it made. The
pair can therefore disagree, and S3.9 reconciles it: an eligible outcome whose
download did not reach the data dataset is examined again, the mirror image of
S3.5, which deletes a download that has no outcome.
The key is never written to /kaggle/working or to the state dataset.
"""

import json
import shutil
import subprocess
import sys
import tarfile
import time
import zipfile
from pathlib import Path

START = time.time()
STOP_EXAMINING = START + 9.5 * 3600  # Kaggle stops a session at 12 h; the rest saves
STOP_RETRYING = START + 9.75 * 3600  # A15's retry does not start after this
INPUT, OUT, TMP = Path("/kaggle/input"), Path("/kaggle/working"), Path("/kaggle/tmp")
WORK, DATA = OUT / "s3_work", OUT / "s3_data"
WORK4, DATA4 = OUT / "s4_work", OUT / "s4_data"
REPO = TMP / "repo"
OWNER = "KAGGLE_USER"  # the Kaggle account that owns the private datasets
STATE_REF = f"{OWNER}/paneldx-s3-state"  # the collected data; GBs
WORK_REF = f"{OWNER}/paneldx-s3-work"  # the examination index; MBs, saved first
LEASE_REF = f"{OWNER}/paneldx-s3-lease"  # "a session is running since ..."; tiny
LEASE_HOURS = 11.5  # a session is over by then, saved or not
MAX_WAIT_HOURS = 3  # wait this long for a running session to save; otherwise leave it
WORKERS = "6"
UPLOAD_TRIES = 3  # a 429 on the upload itself must not cost the session
PINS = ["pandas==3.1.1", "numpy==2.5.5", "pyarrow==25.0.1", "openpyxl==3.1.5", "kaggle==2.2.5"]
FINISHED = ("eligible target reached", "prefix examined")


def log(msg):
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')} UTC] {msg}", flush=True)


def status(text):
    (OUT / "STATUS.txt").write_text(text + "\n")
    log(text)


def kaggle(*args):
    result = subprocess.run(["kaggle", *args], capture_output=True, text=True)
    tail = (result.stdout + result.stderr).strip().splitlines()[-3:]
    log(f"kaggle {' '.join(args[:2])}: exit {result.returncode} {' | '.join(tail)[:300]}")
    return result.returncode == 0


def one(root, pattern):
    found = sorted(Path(root).rglob(pattern))
    return found[-1] if found else None


def unpack_all(root):
    """Kaggle may or may not unpack an uploaded archive; unpack whatever is left."""
    for _ in range(3):
        archives = [p for p in Path(root).rglob("*") if p.is_file() and p.name.endswith((".zip", ".tar", ".tar.gz"))]
        if not archives:
            return
        for a in archives:
            target = a.parent / a.name.split(".")[0]
            target.mkdir(exist_ok=True)
            if a.name.endswith(".zip"):
                with zipfile.ZipFile(a) as z:
                    z.extractall(target)
            else:
                with tarfile.open(a) as t:
                    t.extractall(target, filter="data")
            a.unlink()


def setup():
    log("installing " + " ".join(PINS))
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", *PINS], check=True)
    entry = one(INPUT, "collect_kaggle_s3.py")  # the repository, unpacked by Kaggle
    shutil.copytree(entry.parents[2], REPO, dirs_exist_ok=True)
    digests = one(INPUT, "other_digests.json")
    (REPO / "_s3_driver.py").write_text(
        "import json, sys\n"
        "from scripts.prevalence import collect_openml_s1 as s1\n"
        f"s1.other_digests = lambda: json.load(open({str(digests)!r}))  # no git here\n"
        "from pathlib import Path\n"
        "s1._local_path = lambda target, root: str(  # S3.8: the fixed rule, as in the repo\n"
        "    Path('tests/validation/data/prevalence') / target.relative_to(root))\n"
        "import importlib\n"
        "module = importlib.import_module('scripts.prevalence.' + sys.argv[1])\n"
        "sys.exit(module.main(sys.argv[2:]))\n"
    )
    log(f"repository {entry.parents[2].name}")


def fetch(ref, name):
    """A saved dataset, unpacked; None when there is nothing saved yet."""
    target = TMP / name
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    if not kaggle("datasets", "download", ref, "-p", str(target), "--unzip", "-o"):
        return None
    unpack_all(target)
    return target


def restore():
    """The pass so far: the index from WORK_REF, the data from STATE_REF.

    Before S3.9 the index was saved inside STATE_REF; a session that finds no
    WORK_REF yet falls back to the copy in STATE_REF, so the split needs no
    migration step of its own.
    """
    data_root = fetch(STATE_REF, "state")
    work_root = fetch(WORK_REF, "work")
    for root, names in ((work_root, ("s3_work", "s4_work")),
                        (data_root, ("s3_data", "s4_data", "s3_work", "s4_work"))):
        if root is None:
            continue
        for name in names:
            dest = {"s3_work": WORK, "s3_data": DATA, "s4_work": WORK4, "s4_data": DATA4}[name]
            if dest.exists() and any(dest.iterdir()):
                continue  # the index dataset wins over the older copy in STATE_REF
            found = sorted(p for p in root.rglob(name) if p.is_dir())
            if found:
                shutil.copytree(found[-1], dest, dirs_exist_ok=True)
    for root in (data_root, work_root):
        if root is not None:
            shutil.rmtree(root, ignore_errors=True)
    if not (WORK / "prefix.json").exists():
        log("no saved index with an s3_work/prefix.json: this is the first session")
        return False
    n3, n4 = len(list(WORK.glob("0*.json"))), len(list(WORK4.glob("0*.json")))
    log(f"restored: S3 {n3} datasets examined, S4 {n4}")
    return True


def reconcile():
    """S3.9: examine again every eligible dataset whose download was not saved.

    The index is saved before the data, so a session killed in the data upload
    leaves outcomes whose files never arrived. An eligible outcome (reason null)
    whose data dir is missing or empty is moved to data_missing/ and its dataset
    is examined again; examine() deletes the matching partial download, if any,
    under S3.5. Only eligible outcomes carry files, so nothing else can drift.
    """
    for work, data in ((WORK, DATA), (WORK4, DATA4)):
        keep = work / "data_missing"
        moved = 0
        for path in sorted(work.glob("0*.json")):
            record = json.loads(path.read_text())
            if record.get("reason") is not None or not record.get("id"):
                continue
            folder = data / record["id"]
            if folder.is_dir() and any(f.is_file() for f in folder.rglob("*")):
                continue
            keep.mkdir(exist_ok=True)
            shutil.move(str(path), keep / path.name)
            moved += 1
        if moved:
            log(f"S3.9: {moved} eligible datasets in {work.name} lost their download; "
                "examined again")


def upload(stage, ref, title, note):
    """A new version of one dataset, retried: a 429 here would cost the session."""
    meta = {"title": title, "id": ref, "licenses": [{"name": "other"}]}
    (stage / "dataset-metadata.json").write_text(json.dumps(meta))
    for attempt in range(1, UPLOAD_TRIES + 1):
        if kaggle("datasets", "version", "-p", str(stage), "-m", note[:200]):
            return True
        if attempt == 1 and kaggle("datasets", "create", "-p", str(stage)):
            return True  # private by default; the first session, when there is no dataset
        if attempt < UPLOAD_TRIES:
            pause = 120 * attempt
            log(f"{ref}: upload attempt {attempt} failed; {pause} s and again")
            time.sleep(pause)
    log(f"{ref}: UPLOAD FAILED after {UPLOAD_TRIES} attempts")
    return False


def archive(stage, name, paths):
    """paths into stage/name.tar.gz. compresslevel 1: the data is compressed
    already, and the session is killed at 12 h whatever it is doing."""
    started = time.time()
    with tarfile.open(stage / f"{name}.tar.gz", "w:gz", compresslevel=1) as t:
        for path in paths:
            if path.exists():
                t.add(path, arcname=path.name)
    size = (stage / f"{name}.tar.gz").stat().st_size / 1e6
    log(f"{name}.tar.gz: {size:.0f} MB in {(time.time() - started) / 60:.1f} min")


def save(note):
    """The index first, then the data, as two datasets (S3.9).

    The index is what an interrupted session must not lose: it is the record of
    which datasets have been examined, and it is small. The data upload is the
    one that can run out of time.
    """
    results = []
    for name, ref, title, paths in (
        ("work", WORK_REF, "paneldx s3 work", (WORK, WORK4)),
        ("state", STATE_REF, "paneldx s3 state", (DATA, DATA4)),
    ):
        stage = TMP / f"{name}_up"
        shutil.rmtree(stage, ignore_errors=True)
        stage.mkdir(parents=True)
        archive(stage, name, paths)
        started = time.time()
        ok = upload(stage, ref, title, note)
        log(f"{ref}: {'saved' if ok else 'FAILED'} in {(time.time() - started) / 60:.1f} min")
        shutil.rmtree(stage, ignore_errors=True)  # /kaggle/tmp is not large
        results.append(ok)
    if not all(results):
        log("SAVE INCOMPLETE: what did not upload is lost. The notebook's retained output "
            "holds STATUS.txt, not s3_work/s3_data, so there is nothing to recover from it; "
            "the next session resumes from what did upload and reconciles (S3.9)")
    return all(results)


def read_lease():
    target = TMP / "lease"
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    if not kaggle("datasets", "download", LEASE_REF, "-p", str(target), "--unzip", "-o"):
        return {}
    unpack_all(target)
    found = one(target, "lease.json")
    return json.loads(found.read_text()) if found else {}


def write_lease(lease):
    stage = TMP / "lease_up"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    (stage / "lease.json").write_text(json.dumps(lease))
    meta = {"title": "paneldx s3 lease", "id": LEASE_REF, "licenses": [{"name": "other"}]}
    (stage / "dataset-metadata.json").write_text(json.dumps(meta))
    if not kaggle("datasets", "version", "-p", str(stage), "-m", lease["state"]):
        kaggle("datasets", "create", "-p", str(stage))


def wait_for_running_session():
    """True to go on; False when another session runs too long to wait for."""
    lease = read_lease()
    if lease.get("state") != "running":
        return True
    wait = lease["started"] + LEASE_HOURS * 3600 - time.time()
    if wait <= 0:
        log("an earlier session never marked itself saved; its lease has expired")
        return True
    if wait > MAX_WAIT_HOURS * 3600:
        return False
    log(f"another session is running; waiting {wait / 3600:.1f} h for it to save")
    time.sleep(wait + 600)  # and 10 minutes for its saved version to be processed
    return True


def last_pass(work=WORK):
    passes = work / "passes.jsonl"
    if not passes.exists():
        return {}
    lines = [line for line in passes.read_text().splitlines() if line.strip()]
    return json.loads(lines[-1]) if lines else {}


def collector(*args, check=True):
    env = dict(__import__("os").environ, PYTHONPATH=str(REPO))
    cmd = [sys.executable, str(REPO / "_s3_driver.py"), *args]
    return subprocess.run(cmd, cwd=REPO, env=env, check=check)


def summary():
    collector("collect_kaggle_s3", "status", "--work", str(WORK), check=False)
    if (WORK4 / "prefix.json").exists():
        collector("collect_kaggle_s4", "status", "--work", str(WORK4), check=False)


def all_done():
    return (WORK / "DONE").exists() and (WORK4 / "DONE").exists()


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    DATA.mkdir(parents=True, exist_ok=True)
    setup()
    if not wait_for_running_session():
        status("another S3 session is still running; this run stops, the next one continues")
        return
    if restore():
        reconcile()
    if all_done():
        summary()
        status("ALL DONE: S3 DONE, S4 DONE (found done at start; the schedule can be turned off.)")
        return
    write_lease({"state": "running", "started": START})
    try:
        session()
    finally:  # whatever happened, the pass so far is saved and the lease released
        if all_done():
            note = "ALL DONE: S3 DONE, S4 DONE"
        elif (WORK / "DONE").exists():
            note = "S3 DONE; S4 continues next session"
        else:
            note = "S3 session ended; continues next session"
        saved = save(f"{note}: S3 {json.dumps(last_pass())} S4 {json.dumps(last_pass(WORK4))}")
        write_lease({"state": "saved" if saved else "save_failed", "started": START,
                     "ended": time.time(), "note": note})
        status(note + f" ({(time.time() - START) / 3600:.1f} h this session)")


def requeue_collector_fault():
    """S3.8: a dataset whose examination crashed in the collector's own path rule
    (IndexError) has no outcome. Its crash record is kept in collector_fault/ and
    the dataset is examined again; its unread download is deleted by examine."""
    keep = WORK / "collector_fault"
    moved = 0
    for path in sorted(WORK.glob("0*.json")):
        if json.loads(path.read_text()).get("reason") == "examine_error:IndexError":
            keep.mkdir(exist_ok=True)
            shutil.move(str(path), keep / path.name)
            moved += 1
    if moved:
        log(f"S3.8: {moved} datasets crashed in the collector's path rule; examined again")


def run_pass(module, work, data, until, list_args=()):
    """One supplement's pass (S3.4, A15); True when it is done."""
    work.mkdir(parents=True, exist_ok=True)
    data.mkdir(parents=True, exist_ok=True)
    if (work / "DONE").exists():
        return True
    if not (work / "prefix.json").exists():
        collector(module, "list", "--work", str(work), "--pace", "1", *list_args)
    if last_pass(work).get("reason") not in FINISHED and not (work / "RETRIED").exists():
        if time.time() < STOP_EXAMINING:
            collector(module, "examine", "--work", str(work), "--data", str(data),
                      "--workers", WORKERS, "--pace", "2", "--until-eligible", str(until),
                      "--deadline", str(STOP_EXAMINING))
    finished = last_pass(work).get("reason") in FINISHED or (
        last_pass(work).get("reason") == "A15 retry")
    if finished and not (work / "RETRIED").exists():
        if time.time() < STOP_RETRYING:
            collector(module, "retry", "--work", str(work), "--data", str(data))
            (work / "RETRIED").write_text(time.strftime("%Y-%m-%dT%H:%M:%S") + "\n")
        else:
            finished = False  # the retry runs at the start of the next session
            log(f"{module}: pass finished; A15 retry left for the next session")
    if finished and (work / "RETRIED").exists():
        (work / "DONE").write_text(time.strftime("%Y-%m-%dT%H:%M:%S") + "\n")
        log(f"{module}: DONE")
        return True
    return False


def session():
    requeue_collector_fault()
    if run_pass("collect_kaggle_s3", WORK, DATA, 120) and time.time() < STOP_EXAMINING:
        run_pass("collect_kaggle_s4", WORK4, DATA4, 50,
                 list_args=("--s3-prefix", str(WORK / "prefix.json")))
    summary()


if __name__ == "__main__":
    main()
