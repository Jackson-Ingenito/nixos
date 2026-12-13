{
    description = "surface_nixos";
    inputs = {
        nixpkgs.url = "nixpkgs/nixos-26.05";
        nixpkgs-unstable.url = "github:NixOS/nixpkgs/nixos-unstable";
        home-manager = {
            url = "github:nix-community/home-manager/release-26.05";
            inputs.nixpkgs.follows = "nixpkgs";
        };
    };

    outputs = {self, nixpkgs, nixpkgs-unstable, home-manager, ...}: {
        nixosConfigurations.surface = nixpkgs.lib.nixosSystem {
            system = "x86_64-linux";
            specialArgs = {
                    unstable = import nixpkgs-unstable {
                      system = "x86_64-linux";
                      config.allowUnfree = true;
                    };
                  };
            modules = [
                ./configuration.nix
                home-manager.nixosModules.home-manager
                {
                    home-manager = {
                        useGlobalPkgs = true;
                        useUserPackages = true;
                        users.Jackson = import ./home.nix;
                        backupFileExtension = "backup";
                    };
                }
            ];
        };
    };
}
