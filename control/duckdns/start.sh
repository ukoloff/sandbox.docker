dnsip=$(getent ahostsv4 $DOMAIN.duckdns.org | awk '{print $1}' | grep -E '^([0-9]+[.]){3}[0-9]+$' | head -n1)
myip=$(ip -o -4 addr show dev ${IFACE:-eth0} | head -n1 | awk '{print $4}' | cut -d/ -f1)
echo $dnsip '->' $myip
wget -q -O- "https://www.duckdns.org/update?domains=$DOMAIN&token=$DUCKDNS_TOKEN&ip=$myip&verbose=true"
exec sleep infinity
