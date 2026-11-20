"""Run the stage-2 probe scripts (probes2.py, ui.py) against the stage-4 service with the stage-2
candidate key set widened by the stage-3 and stage-4 keys. Usage: review/stage-2/py s2wrap4.py <script> <out> [names]"""
import os
import runpy
import sys

S2 = "/home/geekendzone/band-work/dossier-dark-factory/review/stage-2/probes"
sys.path[:0] = [S2, os.path.join(S2, "..", "oracle"), os.path.join(S2, "..", "..", "stage-1", "probes")]
import score2  # noqa: E402
score2.CAND_KEYS = score2.CAND_KEYS | {"true_from", "learned_at", "origin"}
script = sys.argv[1]
sys.argv = sys.argv[1:]
runpy.run_path(os.path.join(S2, script), run_name="__main__")
