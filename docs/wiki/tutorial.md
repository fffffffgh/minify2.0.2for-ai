## Installation

Minify is available for Windows, Linux and Mac<sup>1</sup>!

You can download the archives and Windows portable executable from the link below:

https://egezenn.github.io/dota2-minify

<sup>1</sup>: Only through [running from source](development.md).

## Running

Run the Windows portable executable directly, or extract the `.zip` archive to someplace you like. You can also use the Windows setup installer.

> [!WARNING]
>
> - If the `Minify` executable is missing after extraction, use [7-Zip](https://github.com/ip7z/7zip) or any other software that supports ZIP spec v6.3. `unzip` specifically will skip most files, including the main executable.
> - On Linux you may have to run `chmod +x ./Minify` to grant execution permissions if nothing happens after running the executable.

Select the mods you'd like, the language you want to use and patch!

You can view information about a mod on their respective `Details` page. You can also look at them through [here](https://egezenn.github.io/dota2-minify/mods.html).

Steam may restart while Minify is adjusting your Dota2 launch options. Then you're good to go!

> [!INFO]
> You may see some mods grayed out/untickable. For these, you need the [Workshop DLC](troubleshooting_faq.md?id=workshop-tools-dlc).

## Installing mods

You can find more mods, plugins and themes with the included browser plugins.

### Switching from regular Minify

Mods you installed for the regular Minify keep working: copy their folders into `Minify/mods`. To carry everything over, open **Settings → Import mods from regular Minify** and press the button: the old install is found by itself (registry entry of its installer, standard folders such as `%LOCALAPPDATA%\Dota2-Minify`, otherwise a search of the AppData/Desktop/Downloads/Documents folders; a folder or the `mods.json` file itself can also be typed into the field). Every mod that exists in both installs gets the state it had there — enabled or disabled — and mods that were enabled there but are missing here are copied over from its `mods` folder. Mods that cannot be resolved are listed in the result; nothing is deleted. Hero mods without a `categories` entry in their manifest are listed under **Heroes** automatically.

The other way round, **Settings → Save config for regular Minify → Save config** writes your current checkboxes as `mods.json` — the file regular Minify reads its selection from (`Dota2-Minify\config\mods.json`). Without a typed path a save dialog opens, in the `config` folder of the regular Minify found through the same search (registry, standard folders, search); pick that folder and regular Minify starts with the same selection.

## Uninstalling Minify

The **UNINSTALL** button in the header removes Minify itself after a confirmation: first what it left in Dota 2 and Steam (its `pak66_*.vpk` files in the language folders, the `prelaunch` entry in the Dota 2 launch options, the language switch and the patching leftovers in `dota_addons\minify`), then the configs, logs, cache and mods, and finally — once the window has closed — the program folder along with the Start menu shortcut and the registry entry of the setup. Nothing of that is touched when it is already gone. The CLI keeps the mods-only removal: `Minify uninstall` (`--force` also empties the language folders).

<!-- TODO: settings, pictures.. -->
