#!/bin/zsh
cd "${0:A:h}"
umask 077
exec .venv/bin/python -m zhijian.xsearch
