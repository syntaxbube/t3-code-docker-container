# This Umbrel's IP addresses, so Paperclip accepts the app when it's opened by IP address.
# umbrelOS opens HTTPS apps at https://<address used for Umbrel>:<app port>. Paperclip's host
# check compares the bare address, but its sign-in origin check needs the address with the
# port, so each IP is listed both ways.
t3code_paperclip_hosts=""
for t3code_paperclip_ip in $(hostname --all-ip-addresses 2> /dev/null); do
  case "${t3code_paperclip_ip}" in
    *:*) t3code_paperclip_with_port="[${t3code_paperclip_ip}]:8864" ;;
    *) t3code_paperclip_with_port="${t3code_paperclip_ip}:8864" ;;
  esac
  t3code_paperclip_hosts="${t3code_paperclip_hosts}${t3code_paperclip_ip},${t3code_paperclip_with_port},"
done
export APP_T3CODE_PAPERCLIP_LOCAL_IPS="${t3code_paperclip_hosts%,}"
