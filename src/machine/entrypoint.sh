#!/bin/sh
set -eu
# OpenSSH resolves the invoking UID through passwd even when HOME is set.
mkdir -p "$HOME"
if ! getent passwd "$(id -u)" >/dev/null; then
    cp /etc/passwd "$HOME/passwd"
    printf 'author:x:%s:%s:Task author:%s:/bin/sh\n' "$(id -u)" "$(id -g)" "$HOME" >> "$HOME/passwd"
    export NSS_WRAPPER_PASSWD="$HOME/passwd" NSS_WRAPPER_GROUP=/etc/group
    export LD_PRELOAD=/usr/local/lib/libnss_wrapper.so
fi
exec "$@"
