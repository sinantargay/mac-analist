#!/bin/bash
# Oracle Cloud Shell'de çalıştırılır:  curl -s .../sunucu/olustur.sh | bash -s <KURULUM_KODU>
# Cloud Shell'e özel bir SSH anahtarı üretir, ücretsiz (E2.1.Micro) bir sunucu açar ve kur.sh'i ona verir.
set -e
KOD="$1"; [ ${#KOD} -ge 16 ] || { echo "Kurulum kodu eksik"; exit 1; }
C="$OCI_TENANCY"
mkdir -p ~/.ssh; [ -f ~/.ssh/ma ] || ssh-keygen -t ed25519 -N '' -f ~/.ssh/ma -q
AD=$(oci iam availability-domain list -c "$C" --query 'data[1].name' --raw-output)
SUB=$(oci network subnet list -c "$C" --query "data[?contains(\"display-name\",'public')].id | [0]" --raw-output)
IMG=$(oci compute image list -c "$C" --operating-system "Canonical Ubuntu" --operating-system-version "24.04" --shape VM.Standard.E2.1.Micro --sort-by TIMECREATED --query 'data[0].id' --raw-output)
curl -s https://raw.githubusercontent.com/sinantargay/mac-analist/master/sunucu/kur.sh -o ~/kur.sh
sed -i "s/^KURULUM_KODU=.*/KURULUM_KODU=\"$KOD\"/" ~/kur.sh
echo "AD=$AD"; echo "Subnet=$SUB"; echo "Image=$IMG"
ID=$(oci compute instance launch -c "$C" --availability-domain "$AD" --shape VM.Standard.E2.1.Micro \
  --subnet-id "$SUB" --image-id "$IMG" --assign-public-ip true --display-name mac-analist-2 \
  --ssh-authorized-keys-file ~/.ssh/ma.pub --user-data-file ~/kur.sh \
  --wait-for-state RUNNING --query 'data.id' --raw-output)
IP=$(oci compute instance list-vnics --instance-id "$ID" --query 'data[0]."public-ip"' --raw-output)
echo "$IP" > ~/ma_ip
echo "YENI SUNUCU: $IP"
