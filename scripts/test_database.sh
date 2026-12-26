#!/bin/sh
# The PostgreSQL test database inside the container. Only this container can reach it, through a file socket.
# Usage: test_database.sh create | start
set -e
DATA=/var/lib/vouch/data
# Its content is made up and rebuilt at every start, so speed matters more than surviving a crash.
OPTIONS="-c listen_addresses='' -c unix_socket_directories=/tmp -c shared_buffers=16MB -c max_connections=20 \
 -c fsync=off -c synchronous_commit=off -c full_page_writes=off -c jit=off"
start() {
  rm -f "$DATA/postmaster.pid"  # left behind if the container was stopped suddenly
  pg_ctl -D "$DATA" -o "$OPTIONS" -l /tmp/postgres.log -w start > /dev/null
}
case "$1" in
  create)
    initdb -D "$DATA" --auth=trust --encoding=UTF8 --locale=C.UTF-8 > /dev/null
    start
    createdb -h /tmp sandbox
    pg_ctl -D "$DATA" -w stop > /dev/null ;;
  start) start ;;
  *) echo "Use create or start" >&2; exit 2 ;;
esac
