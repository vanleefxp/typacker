# `typacker`: Typst package development helper script

In the development of Typst packages, I found that every time when I am creating a new package, some procedures, like creating a `typst.toml` config file, a `src` directory, a `README.md` documentation and `LICENSE.txt` file, are always the same. Also, every time I want to publish my package to Typst Universe, I need to select the files that goes to the Typst packages repository. Doing these works manually can be tiresome, so I decide to write a simple Python script `typacker` to simplify such process.

<!--
This script currently has 4 sub-commands: `new`, `export`, `doc` and `copy`. Below is an introduction to these commands.

# `new`: initializing a new package

# `export`:  -->