#!/bin/sh
# Створює окрему базу даних для інтеграційних тестів, щоб тести не чіпали
# робочі дані. Скрипти з docker-entrypoint-initdb.d виконуються лише один раз,
# під час першої ініціалізації тому з даними.
set -e

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<EOSQL
CREATE DATABASE "${TEST_DB_NAME:-library_test}" OWNER "$POSTGRES_USER";
EOSQL
