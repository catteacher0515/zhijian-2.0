#!/bin/zsh
set -eu
cd "${0:A:h}"
.venv/bin/python -m zhijian.promote
