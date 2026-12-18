"""Start the OmniPro 220 assistant on loopback.  Usage: python run.py [--port 8220]"""
import argparse

import uvicorn

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8220)
    args = ap.parse_args()
    print(f"OmniPro 220 assistant -> http://127.0.0.1:{args.port}  (loopback only, Ctrl+C to stop)")
    # Host is fixed: this app is not meant to be reachable from the network.
    uvicorn.run("app.server:app", host="127.0.0.1", port=args.port, log_level="warning")
