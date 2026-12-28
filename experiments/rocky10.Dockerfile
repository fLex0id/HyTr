FROM quay.io/rockylinux/rockylinux:10
ENV container=docker
RUN dnf -y install systemd dbus shadow-utils procps-ng iputils kmod diffutils findutils gzip \
    && install -d -m 755 /usr/local/bin /usr/local/sbin
# Let the actual installer resolve the application packages under R16.
COPY hytr.sh /ci-build/hytr.sh
RUN bash -euc 'source <(sed "\$d" /ci-build/hytr.sh); os_detect; \
    test "$PM" = dnf; test "$OS_ID:$OS_VER" = rocky:10; \
    HYTR_ACCEPT_DOWNLOADS=1 hytr_dependencies server reverse-hy2; \
    cat /etc/rocky-release; rpm -q wireguard-tools qrencode nginx; \
    dnf clean all; rm /ci-build/hytr.sh'
STOPSIGNAL SIGRTMIN+3
CMD ["/sbin/init"]
