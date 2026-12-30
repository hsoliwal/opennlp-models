#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the model inventory against tiny, synthetic local model JARs.

Run with the exact old/new ModelValidator.java files and JDK 21.
No external model, network or model inference is used.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile


def require(ok, message):
    if not ok:
        raise ValueError(message)


def run(source, bin_dir):
    source = source.resolve(strict=True)
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        classes = root / "classes"
        classes.mkdir()
        javac = str(bin_dir / "javac")
        java = str(bin_dir / "java")
        subprocess.run([javac, "--release", "21", "-Xlint:all", "-Werror", "-d",
                        str(classes), str(source)], check=True)
        results = {}
        for name, model_names, expected in (
            ("complete", ("fixture-a.bin", "fixture-b.bin"), True),
            ("incomplete", ("fixture-a.bin", "fixture-c.bin"), False),
            ("count", ("fixture-a.bin",), False),
        ):
            project = root / name
            test_dir = project / "opennlp-models-test"
            test_dir.mkdir(parents=True)
            (classes / "expected-models.txt").write_text("fixture-a.bin\nfixture-b.bin\n", encoding="utf-8")
            for i, model in enumerate(model_names):
                dest = project / ("model" + str(i)) / "target"
                dest.mkdir(parents=True)
                payload = ("Synthetic model " + model).encode()
                digest = hashlib.sha256(payload).hexdigest()
                with zipfile.ZipFile(dest / ("opennlp-models-fixture-" + str(i) + ".jar"), "w") as jar:
                    jar.writestr(model, payload)
                    jar.writestr("META-INF/opennlp/models.properties",
                                 model + ".language=en\n" + model + ".sha256=" + digest + "\n")
            result = subprocess.run([java, "-cp", str(classes), "org.apache.opennlp.ModelValidator",
                                     str(test_dir)], capture_output=True, timeout=20, text=True)
            observed = result.returncode == 0
            results[name] = {"expected_success": expected, "observed_success": observed,
                             "match": observed == expected}
        return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--java-home", type=Path, default=Path(os.environ.get("JAVA_HOME", "")))
    args = parser.parse_args()
    old = run(args.baseline, args.java_home / "bin")
    new = run(args.candidate, args.java_home / "bin")
    require([k for k, v in old.items() if not v["match"]] == ["incomplete"], "baseline regression was not isolated")
    require(all(v["match"] for v in new.values()), "updated implementation failed")
    print(json.dumps({"schema":"opennlp.inventory.synthetic.v1",
                      "baseline_sha256": hashlib.sha256(args.baseline.read_bytes()).hexdigest(),
                      "candidate_sha256": hashlib.sha256(args.candidate.read_bytes()).hexdigest(),
                      "baseline":old,"candidate":new,"status":"PASS",
                      "scope":"Synthetic JDK compilation and three inventory cases. No released model built."}, indent=2))


if __name__ == "__main__":
    main()
