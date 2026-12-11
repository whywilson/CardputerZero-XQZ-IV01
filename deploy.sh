#!/bin/sh
# SSH keys or ssh-agent recommended. This script stores no credentials.
set -eu
cd "$(dirname "$0")"
HOST=${1:?Usage: ./deploy.sh HOST USER}
APP_USER=${2:?Usage: ./deploy.sh HOST USER}
case "$HOST" in -*) echo 'Invalid SSH host' >&2; exit 1 ;; esac
./build.sh
python3 tools/package_deb.py
STAGE=$(ssh -l "$APP_USER" "$HOST" 'mktemp -d /tmp/xqz-iv01-install.XXXXXXXX')
case "$STAGE" in /tmp/xqz-iv01-install.*) ;; *) echo 'Invalid staging path' >&2; exit 1 ;; esac
case "$STAGE" in *[!A-Za-z0-9_./-]*) echo 'Unexpected staging path characters' >&2; exit 1 ;; esac
scp dist/xqz-iv01_0.1.0_arm64.deb "$APP_USER@$HOST:$STAGE/package.deb"
ssh -t -l "$APP_USER" "$HOST" "sudo apt install '$STAGE/package.deb'"
