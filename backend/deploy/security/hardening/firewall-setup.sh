#!/usr/bin/env bash

set -euo pipefail

ufw --force reset

ufw default deny incoming
ufw default allow outgoing

ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp

ufw deny 5432/tcp
ufw deny 6379/tcp
ufw deny 9200/tcp
ufw deny 9300/tcp
ufw deny 27017/tcp
ufw deny 3306/tcp

ufw logging on

ufw --force enable

ufw status verbose
