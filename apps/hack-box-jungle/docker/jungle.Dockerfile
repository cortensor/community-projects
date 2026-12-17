# Arch with the BlackArch repository: one more tool is one more word in the list below.
# Arch always installs the newest version, so the finished image is what we keep and share.
FROM blackarchlinux/blackarch:latest
RUN sed -i 's/^#*ParallelDownloads.*/ParallelDownloads = 2\nDisableDownloadTimeout/' /etc/pacman.conf; \
 for try in 1 2 3 4 5 6; do \
  pacman -Syu --noconfirm --needed nikto whatweb feroxbuster nuclei nuclei-templates wapiti && break; \
  [ "$try" = 6 ] && exit 1; sleep 5; done; \
 rm -rf /var/lib/pacman/sync/* /var/cache/pacman/pkg/*
ENV HOME=/tmp
USER 65534:65534
