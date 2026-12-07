{ pkgs ? import <nixpkgs> {} }:

pkgs.python3Packages.buildPythonApplication {
  pname = "done";
  version = "0.2.0";
  pyproject = true;

  src = ./.;

  build-system = with pkgs.python3Packages; [
    setuptools
  ];

  dependencies = with pkgs.python3Packages; [
    textual
    rich
    xlrd
  ];

  doCheck = false;
}
