"""Run a stage-2 probe script (probes2.py, ui.py) against the stage-3 service, with the stage-2 candidate
key set widened by true_from and learned_at. Usage: review/stage-2/py s2wrap.py <script> <out> [names]"""
import sys, os, runpy
HERE = "/home/geekendzone/band-work/dossier-dark-factory/review/stage-2/probes"
sys.path[:0] = [HERE, os.path.join(HERE, "..", "oracle"), os.path.join(HERE, "..", "..", "stage-1", "probes")]
import score2
score2.CAND_KEYS = score2.CAND_KEYS | {"true_from", "learned_at"}
script = sys.argv[1]; sys.argv = sys.argv[1:]
runpy.run_path(os.path.join(HERE, script), run_name="__main__")
