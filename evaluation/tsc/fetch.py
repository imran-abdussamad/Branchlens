"""Fetch the prospective sample with the same pinned-SHA transport as the pilot."""
from pathlib import Path
import importlib.util

here = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('fetch_pairs', here.parent / 'step2/fetch.py')
fetch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch)
fetch.SOURCES = {key: value for key, value in fetch.SOURCES.items()
                 if key in {'pool/consola','pool/defu','pool/ky','pool/mitt','pool/ofetch','pool/p-queue'}}
if __name__ == '__main__':
    fetch.main(here / "sample.json")
