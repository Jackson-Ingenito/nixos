{
  description = "Jackson's machines: surface, mantle, core";

  # Step 1 keeps the exact inputs (and flake.lock) the Surface already uses,
  # so the restructured config builds the same system. The 26.11 upgrade is a separate step.
  inputs = {
    nixpkgs.url = "nixpkgs/nixos-26.05";
    nixpkgs-unstable.url = "github:NixOS/nixpkgs/nixos-unstable";
    home-manager = {
      url = "github:nix-community/home-manager/release-26.05";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs = { self, nixpkgs, nixpkgs-unstable, home-manager, ... }:
    let
      system = "x86_64-linux";

      # individual packages that aren't in stable yet (e.g. linecast)
      unstable = import nixpkgs-unstable {
        inherit system;
        config.allowUnfree = true;
      };

      # every machine = its own hosts/<name> folder + the shared modules + Home Manager
      mkHost = name: nixpkgs.lib.nixosSystem {
        inherit system;
        specialArgs = { inherit unstable; };
        modules = [
          (./hosts + "/${name}")       # hosts/<name>/default.nix
          ./modules/common.nix
          ./modules/desktop.nix
          home-manager.nixosModules.home-manager
          {
            home-manager = {
              useGlobalPkgs = true;
              useUserPackages = true;
              users.Jackson = import ./home/home.nix;
              backupFileExtension = "backup";
            };
          }
        ];
      };
    in
    {
      nixosConfigurations = {
        surface = mkHost "surface";
        # mantle = mkHost "mantle";   # step 2
        # core   = mkHost "core";     # later
      };
    };
}
