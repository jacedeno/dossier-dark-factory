"""Run a stage-3 (or, through it, stage-2) probe script against the stage-4 service with the candidate
and field key sets widened by the stage-4 keys (origin; origins, corroborated, corroborated_since).
Field-list checks that expect exactly seven fields fail by design against stage 4 and are read by
the reviewer, not counted. Usage: review/stage-2/py s3wrap.py <script.py> <out> [names]"""
import os
import runpy
import sys

S3 = "/home/geekendzone/band-work/dossier-dark-factory/review/stage-3/probes"
sys.path[:0] = [S3, os.path.join(S3, "..", "oracle"), os.path.join(S3, "..", "..", "stage-2", "probes"),
                os.path.join(S3, "..", "..", "stage-2", "oracle"), os.path.join(S3, "..", "..", "stage-1", "probes")]
import score2  # noqa: E402
import score3  # noqa: E402
score2.CAND_KEYS = score3.CAND3 | {"origin"}
score3.CAND_EXEC = score3.CAND3 | {"title", "origin"}
score3.FIELD_KEYS = score3.FIELD_KEYS | {"origins", "corroborated", "corroborated_since"}
script = sys.argv[1]
sys.argv = sys.argv[1:]
runpy.run_path(os.path.join(S3, script), run_name="__main__")
