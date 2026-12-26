#!/bin/sh
# Save the app's database, and prove that the file can be restored. The live database is only read.
# Usage: backup.sh save <file>     needs DATABASE_URL
#        backup.sh check <file>    restores into a new database on CHECK_SERVER, compares every table, removes it
set -e
CHECK_SERVER="${CHECK_SERVER:-postgresql://vouch@%2Ftmp}"
ask() {
  answer=$(psql --no-psqlrc --no-password -v ON_ERROR_STOP=1 -At --dbname="$1" -c "$2" < /dev/null) || return 1
  printf '%s\n' "$answer" | tr -d '\r'
}
counts() {  # one line for each table: name and number of rows
  for table in $(ask "$1" "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY 1"); do
    echo "$table $(ask "$1" "SELECT count(*) FROM \"$table\"")"
  done
}
case "$1" in
  save)
    pg_dump --no-password --format=custom --no-owner --no-privileges --file="$2.part" --dbname="$DATABASE_URL"
    mv "$2.part" "$2"  # so a file with the right name is always complete
    echo "Saved $2" ;;
  check)
    copy="restore_check_$$"
    ask "$CHECK_SERVER/postgres" "CREATE DATABASE $copy" > /dev/null
    trap 'ask "$CHECK_SERVER/postgres" "DROP DATABASE $copy" > /dev/null' EXIT
    pg_restore --exit-on-error --no-owner --no-privileges --dbname="$CHECK_SERVER/$copy" "$2"
    live=$(counts "$DATABASE_URL"); restored=$(counts "$CHECK_SERVER/$copy")
    [ -n "$live" ] || { echo "The live database could not be read" >&2; exit 1; }
    if [ "$live" != "$restored" ]; then
      echo "The restored copy differs from the live database" >&2; exit 1
    fi
    echo "Restored: $(echo "$live" | wc -l | tr -d ' ') tables, $(echo "$live" | awk '{n += $2} END {print n}') rows, the same as the live database" ;;
  *) echo "Use save <file> or check <file>" >&2; exit 2 ;;
esac
