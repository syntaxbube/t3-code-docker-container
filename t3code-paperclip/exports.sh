# Comma-separated IP addresses of this Umbrel, so Paperclip accepts requests made to them.
local_ips=$(hostname --all-ip-addresses 2> /dev/null | tr ' ' ',') || local_ips=""
export APP_T3CODE_PAPERCLIP_LOCAL_IPS="${local_ips}"
