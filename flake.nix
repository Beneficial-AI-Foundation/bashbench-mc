{
  description = "model checking and bashbench";
  inputs = {
    nixpkgs.url = "github:nixos/nixpkgs";
    parts.url = "github:hercules-ci/flake-parts";
  };
  outputs =
    {
      self,
      nixpkgs,
      parts,
    }@inputs:
    parts.lib.mkFlake { inherit inputs; } {
      systems = [
        "aarch64-darwin"
        "x86_64-linux"
      ];
      perSystem =
        { system, ... }:
        {
          devShells.default =
            let
              pkgs = import inputs.nixpkgs {
                inherit system;
                config.allowUnfree = true;
              };
              name = "mc-bashbench-dev";
              buildInputs = with pkgs; [
                z3
                uv
                typst
                typstyle
                nodejs_24
                pnpm
                prettier
                nixfmt
                lefthook
                pandoc
                util-linux # ionice
                claude-code
              ];
            in
            pkgs.mkShell { inherit name buildInputs; };
        };
    };
}
