#!/bin/bash
# Oracle Cloud Shell'de çalıştırılır: sunucunun açılış (seri konsol) kaydını alır, kurulumla ilgili satırları gösterir.
# Hiçbir şeyi değiştirmez.
I=$(oci compute instance list -c "$OCI_TENANCY" --lifecycle-state RUNNING --query 'data[0].id' --raw-output)
echo "Sunucu: $I"
H=$(oci compute console-history capture --instance-id "$I" --wait-for-state SUCCEEDED --query data.id --raw-output 2>/dev/null | tail -1)
oci compute console-history get-content --instance-console-history-id "$H" --length 5000000 --file ~/konsol.txt
echo "---- kurulumla ilgili satirlar ----"
grep -aiE 'cloud-init|scripts|user.?data|datasource|error|fail' ~/konsol.txt | tail -45
