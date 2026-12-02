#!/bin/sh
# Install the relative jiggler on a GLKVM. Run again after each firmware update.
#   ./install.sh root@<kvm-host>
#   SSH_OPTS="-i ~/.ssh/key" INTERVAL=90 ./install.sh root@<kvm-host>
#   ./install.sh root@<kvm-host> uninstall
set -eu

host=${1:?usage: $0 root@<kvm-host> [uninstall]}
interval=${INTERVAL:-60}
dir=$(dirname "$0")
module=/usr/lib/python3.12/site-packages/kvmd_jiggle.py
config=/etc/kvmd/override.d/jiggler.yaml

kvm() { ssh ${SSH_OPTS:-} "$host" "$@"; }

restart() {
    # Separate sessions: the service stop kills any process whose command line
    # matches kvmd/main, including a remote shell that mentions it
    kvm 'sync; /etc/init.d/S98kvmd restart'
    sleep 25
    kvm 'pgrep -af "^kvm[d]/main"' || { echo "kvmd is NOT running, check: logread" >&2; exit 1; }
}

if [ "${2:-}" = uninstall ]; then
    kvm "sed -i '/^import kvmd_jiggle/d' /usr/sbin/kvmd; rm -f $module $config"
    restart
    exit
fi

# Test in a temp dir first: a broken module would stop kvmd from starting
tmp=$(kvm 'mktemp -d')
kvm "cat > $tmp/kvmd_jiggle.py" < "$dir/kvmd_jiggle.py"
kvm "python3 -B - $tmp" < "$dir/check.py"

kvm "set -e
install -m 644 $tmp/kvmd_jiggle.py $module
rm -rf $tmp
printf 'kvmd:\n    hid:\n        jiggler:\n            interval: $interval\n' > $config
grep -q '^import kvmd_jiggle' /usr/sbin/kvmd || sed -i 's/^from kvmd.apps.kvmd import main$/import kvmd_jiggle\n&/' /usr/sbin/kvmd
grep -q '^import kvmd_jiggle' /usr/sbin/kvmd || { echo 'cannot patch /usr/sbin/kvmd' >&2; exit 1; }
/usr/sbin/kvmd -m | grep -A4 'jiggler:'"
restart
