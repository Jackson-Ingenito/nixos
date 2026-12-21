# The Surface: only what is specific to this machine.
{ ... }:

{
  imports = [ ./hardware-configuration.nix ];

  # Bootloader: systemd-boot on UEFI
  boot.loader.systemd-boot.enable = true;
  boot.loader.efi.canTouchEfiVariables = true;

  networking.hostName = "surface";

  # Steam (and the 32-bit graphics it needs)
  programs.steam.enable = true;
  hardware.graphics = {
    enable = true;
    enable32Bit = true;  # Steam and many games are 32-bit
  };

  # The NixOS version this machine was first installed with. Never change it,
  # even after upgrading NixOS (see `man configuration.nix`).
  system.stateVersion = "26.05";
}
