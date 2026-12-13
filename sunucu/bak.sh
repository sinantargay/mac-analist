#!/bin/bash
# Oracle Cloud Shell'de: yeni sunucuya bağlanıp kurulumun durumunu gösterir.
IP=$(cat ~/ma_ip)
ssh -i ~/.ssh/ma -o StrictHostKeyChecking=no -o ConnectTimeout=10 ubuntu@"$IP" \
  'cloud-init status; sudo tail -25 /var/log/mac-analist-kurulum.log; systemctl is-active mac-analist caddy; sudo iptables -L INPUT -n --line-numbers | head -8'
