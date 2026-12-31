#!/usr/bin/env bash
# Logins for a hosted install (docker-compose.server.yml). One line per person in deploy/users/users.txt.
#
#   ./scripts/manage-users.sh add <name>       # makes a random password and prints it once; give it to the person
#   ./scripts/manage-users.sh remove <name>
#   ./scripts/manage-users.sh list
#
# Pass the same compose options you start the stack with in COMPOSE, so Caddy is reloaded in the right copy, e.g.
#   COMPOSE="docker compose -p reg-local-copy --env-file .env --env-file .env.local-copy -f docker-compose.yml -f docker-compose.server.yml -f docker-compose.local-copy.yml"
set -euo pipefail
cd "$(dirname "$0")/.."
FILE=deploy/users/users.txt
COMPOSE="${COMPOSE:-docker compose -f docker-compose.yml -f docker-compose.server.yml}"
mkdir -p deploy/users
touch "$FILE"
chmod 600 "$FILE" 2>/dev/null || true

reload() {
  # Caddy reads the file at load time; the console notices the change by itself.
  if $COMPOSE ps --status running --services 2>/dev/null | grep -qx caddy; then
    MSYS_NO_PATHCONV=1 $COMPOSE exec -T caddy caddy reload --config /etc/caddy/Caddyfile >/dev/null 2>&1 && echo "Caddy reloaded."
  fi
}

name="${2:-}"
case "${1:-}" in
  add)
    [[ "$name" =~ ^[A-Za-z0-9._@-]{1,64}$ ]] || { echo "Give a name: letters, digits, . _ @ - (no spaces)." >&2; exit 1; }
    grep -q "^$name " "$FILE" && { echo "$name already has a login; remove it first to reset the password." >&2; exit 1; }
    # Make the password and its hash with the same bcrypt code the console uses, in a throwaway container,
    # so nothing needs installing here. Prints "password hash".
    pair="$(docker run --rm python:3.12-slim sh -c \
      'pip install -q --disable-pip-version-check --root-user-action=ignore bcrypt==4.3.0 >/dev/null 2>&1 && python -c "
import bcrypt, secrets
p = secrets.token_urlsafe(15)
print(p, bcrypt.hashpw(p.encode(), bcrypt.gensalt(12)).decode())"')"
    password="${pair%% *}"
    hash="${pair#* }"
    [[ "$hash" == \$2* && ${#password} -ge 12 ]] || { echo "Could not make the password." >&2; exit 1; }
    printf '%s %s\n' "$name" "$hash" >> "$FILE"
    echo "Login added: $name"
    echo "Password (shown once, give it to $name privately): $password"
    reload
    ;;
  remove)
    grep -q "^$name " "$FILE" || { echo "No login called $name." >&2; exit 1; }
    grep -v "^$name " "$FILE" > "$FILE.tmp" || true
    mv "$FILE.tmp" "$FILE"
    echo "Login removed: $name"
    reload
    ;;
  list)
    cut -d' ' -f1 "$FILE" | grep -v '^#' | grep -v '^$' || echo "(no logins yet)"
    ;;
  *)
    sed -n 2,9p "$0"; exit 1
    ;;
esac
