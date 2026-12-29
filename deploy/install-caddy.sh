#!/bin/bash
# Sets up one Caddy for every site on the server and adds Skarb to it.
# With OLD_LABEL, takes over the sites of an existing Caddy daemon and replaces it. If one of
# them then answers differently, the old daemon comes back.
# Usage: sudo deploy/install-caddy.sh DOMAIN [OLD_LABEL]
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
source "$here/lib.sh"
require_root
domain="$1"
old="${2:-}"
dir=/Users/services/caddy
label=com.services.caddy
plist="/Library/LaunchDaemons/$label.plist"
old_plist="/Library/LaunchDaemons/$old.plist"
CADDY="$(command -v caddy || echo /opt/homebrew/bin/caddy)"

install -d -o "$SERVICE_USER" -g staff -m 755 "$dir" "$dir/sites" "$dir/logs"
install -d -o "$SERVICE_USER" -g staff -m 700 "$dir/data"
install -m 644 "$here/caddy/Caddyfile" "$dir/Caddyfile"
printf '%s {\n\treverse_proxy 127.0.0.1:8010\n}\n' "$domain" >"$dir/sites/skarb.caddy"

hosts=()
if [[ -n "$old" ]]; then
	config="$(plutil -extract ProgramArguments json -o - "$old_plist" | tr ',' '\n' | sed 's/[]["]//g; s/\\//g' | grep -A1 -x -- --config | tail -1)"
	install -m 644 "$config" "$dir/sites/$old.caddy"
	while read -r host; do hosts+=("$host"); done < <(
		"$CADDY" adapt --config "$config" --adapter caddyfile 2>/dev/null |
			grep -o '"host":\[[^]]*\]' | sed 's/"host"://' | tr -d '[]"' | tr ',' '\n' | sort -u
	)
fi
as_service "$CADDY" validate --config "$dir/Caddyfile" --adapter caddyfile

# The answer of each old site: status and size.
probe() {
	for host in ${hosts[@]+"${hosts[@]}"}; do
		curl -s --max-time 5 -o /dev/null -w "$host %{http_code} %{size_download}\n" \
			-H "Host: $host" http://127.0.0.1/ || true
	done
}
stop() {
	launchctl bootout "system/$1" 2>/dev/null || true
	for _ in {1..30}; do
		launchctl print "system/$1" >/dev/null 2>&1 || return 0
		sleep 1
	done
	return 1
}

before="$(probe)"
if [[ -n "$old" ]]; then stop "$old"; fi
stop "$label"
install -o root -g wheel -m 644 "$here/launchd/$label.plist" "$plist"
launchctl bootstrap system "$plist"
sleep 5
after="$(probe)"
root_cert="$dir/data/pki/authorities/local/root.crt"
if [[ "$before" != "$after" || ! -f "$root_cert" ]]; then
	echo "Something is wrong. Before:" "$before" "After:" "$after" "See $dir/logs/caddy.log" >&2
	stop "$label"
	rm "$plist"
	if [[ -n "$old" ]]; then launchctl bootstrap system "$old_plist"; fi
	exit 1
fi
if [[ -n "$old" ]]; then
	install -d "$dir/replaced"
	mv "$old_plist" "$dir/replaced/"
	echo "Replaced $old. Its files are in $dir/replaced and $dir/sites"
fi
install -m 644 "$root_cert" "$dir/root.crt"
echo "https://$domain is ready. Install $dir/root.crt on every device that opens it"
