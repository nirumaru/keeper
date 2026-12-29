# keeper

A library to learn everything in, kept by Mnemon, its librarian.

## Desktop game

The whole library, modelled in Blender and shown in Unreal Engine 5.8: a round room for Mnemosyne and
her nine Muses, with an olive tree in a pool under the open eye of the dome. Its 31,500 books and
scrolls are separate objects, so each can come to hold a piece of knowledge. Mnemon, the owl-headed
librarian, stands by the pool and turns to look at you; his mind and voice, and the lectern, come
next.

Bronze doors open on the world outside: a gulf in a mythical Greece, 98 km across. Each Muse has a land
of her own there, and whatever you can see from the library's terrace you can walk or fly to:

| Muse | Knowledge | Her land |
| --- | --- | --- |
| Kleio | history | a great temple, half fallen |
| Euterpe | music | a bronze lyre as tall as a tower |
| Thaleia | comedy, the fields | a white village, its windmills and harbour |
| Melpomene | tragedy | a theatre that opens toward the sea |
| Terpsichore | dance | a ring of stone dancers round a pool |
| Erato | love poetry | a round temple among roses and lavender |
| Polymnia | hymns | a monastery on towers of rock |
| Ourania | the stars | an observatory under a turning golden sphere |
| Kalliope | epic song | a lighthouse, burning by day |

Far across the water stands snowy Olympus, with the gods' hall on its summit. Nothing here is
downloaded: the land, plants, textures, models, controls and level are all made by scripts.

```
python art/textures.py                                          # needs numpy, opencv-python, pillow
blender -b --factory-startup --python art/library.py            # needs Blender 5.2
blender -b --factory-startup --python art/mnemon.py             # his cloak is draped by simulation
python art/terrain.py                                           # rivers and rain wear the land down; needs Visual Studio's C compiler
python art/plants.py
blender -b --factory-startup --python art/lands.py
sh game/Scripts/run.sh textures,meshes,materials,scenery        # needs Unreal 5.8
sh game/Scripts/run.sh land
sh game/Scripts/run.sh dressing                                 # these two need much memory: set KEEPER_ONLY to do a few models at a time
sh game/Scripts/run.sh visitor,mnemon,level
```

Then open `game/Keeper.uproject`. The mouse looks, W A S D walks, Shift goes faster, Space jumps, F takes
wing and lands again, and the wheel zooms. In the air, Space rises and Left Ctrl sinks. Esc shows the pointer
and the settings: mouse sensitivity, and flying speed along and up and down, which are remembered.
Unreal's cache is set to `D:/UnrealCache` in `game/Config/DefaultEngine.ini`; change it to suit your disk.

## Web version

The first version of the library, with Mnemon in it.

```
npm install
npm run dev
```
