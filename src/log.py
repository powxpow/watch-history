import logging
import sys

log = logging.getLogger("watch_history")
log.propagate = False 

handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s\t%(message)s'))
log.addHandler(handler)
log.setLevel(logging.INFO)