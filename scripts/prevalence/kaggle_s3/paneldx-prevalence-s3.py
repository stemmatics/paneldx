# paneldx prevalence S3: starter. It puts the Kaggle key from this notebook's secret
# into the environment and runs the current session script (s3_driver.py) from the
# private input dataset, so the notebook itself never needs to change.
# A rate-limited download (HTTP 429) is waited out; if it never succeeds, the copy
# attached as this notebook's input is used instead.
import glob, os, subprocess, sys, time
OWNER = "KAGGLE_USER"  # the Kaggle account that owns the notebook and its private datasets
from kaggle_secrets import UserSecretsClient
key = UserSecretsClient().get_secret("KAGGLE_KEY").strip()
os.environ.update({"KAGGLE_API_TOKEN": key} if key.startswith("KGAT_") else {"KAGGLE_USERNAME": OWNER, "KAGGLE_KEY": key})
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "kaggle==2.2.5"], check=True)
driver = "/kaggle/tmp/boot/s3_driver.py"
for attempt in range(20):
    if subprocess.run(["kaggle", "datasets", "download", f"{OWNER}/paneldx-s3-input", "-f", "s3_driver.py", "-p", "/kaggle/tmp/boot", "-o"]).returncode == 0 and os.path.exists(driver):
        break
    print(f"driver download failed (attempt {attempt + 1}); waiting 90 s", flush=True)
    time.sleep(90)
else:
    driver = sorted(glob.glob("/kaggle/input/**/s3_driver.py", recursive=True))[0]
    print(f"using the attached copy {driver}", flush=True)
exec(compile(open(driver).read(), "s3_driver.py", "exec"))
