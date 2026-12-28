# Environment check for this run

Run at commit 156dea4 (release/0.6.0, the 0.6.0 release code) in a virtual environment built from validation/requirements.txt (Python 3.12.13), paneldx installed from that checkout.

```
numpy 2.5.2
pandas 3.0.5
scikit-learn 1.9.0
scipy 1.18.1
ok    interpreter
ok    pinned packages (16)
ok    protocol document and protocol.json agree
ok    protocol and manifest agree
ok    experiment specification agrees
ok    recorded results carry their provenance
ok    dataset checksums

Ready: protocol 3.33.3 (frozen), baseline paneldx 0.4.0.
Held out (opened once under 3.28.0; evaluated 2026-09-19/20 under the 3.27.0 method as of commit 5f61f7d; results and report in validation/results/held_out/v0.6.0; not to be re-run for later method changes): airfare, jtrain, males, municipalities, murder, usseatbelts.
Locked final test (run once on Kaggle 2026-11-29 06:19-06:42 UTC under 3.33.0 (method 85fc3ae); results in validation/results/held_out_2/v0.6.0; spent): bea_state_income, imf_weo, wdi_population.
```
