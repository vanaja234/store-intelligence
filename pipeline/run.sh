#!/usr/bin/env sh
set -eu
python -m pipeline.detect --input "${1:-data/raw}" --output "${2:-data/events.jsonl}" --store-id "${3:-ST1008}"
