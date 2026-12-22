# Mantle (the ThinkPad): only what is specific to this machine.
{ ... }:

{
  imports = [ ./hardware-configuration.nix ];   # generated during the install

  # Bootloader: systemd-boot on UEFI, same as the Surface
  boot.loader.systemd-boot.enable = true;
  boot.loader.efi.canTouchEfiVariables = true;

  networking.hostName = "mantle";

  # The NixOS version this machine was first installed with. Never change it,
  # even after upgrading NixOS (see `man configuration.nix`).
  system.stateVersion = "26.11";
}
