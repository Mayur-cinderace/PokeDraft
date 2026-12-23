# Transcribed 2026-12-23. EXCERPTS: official eligible-Pokemon page, returned in pieces by web search.
# The page itself renders empty when fetched, so this is NOT the whole list. Only that page's URL was used
# (other regulations/events on the same host were ignored).
BASE_URL="https://web-view.app.pokemonchampions.jp/battle/pages/events/rs179440087330payxlf/en/"
ROSTER_URL=BASE_URL+"pokemon.html"; ITEM_URL=BASE_URL+"item.html"   # item page was fetched in full
THIRD_URL="https://pokemonchampionsmd.online/"
# national dex numbers seen in the excerpts
SEEN_DEX={int(x) for x in """3 6 9 15 18 24 25 26 36 38 40 45 53 59 65 68 71 80 83 94 115 121 122 127 128 130 132 134 135 136 142 143
149 154 157 160 168 181 184 186 196 197 199 205 208 211 212 214 227 229 248 254 257 260 279 282 302 303 306 308 310 317 319 323
324 326 330 334 335 336 350 351 352 354 358 359 362 373 376 377 378 379 380 381 389 392 395 398 405 407 409 411
475 479 500 560 563 569 571 579 584 587 604 609 614 615 618 623 635 637 638 639 640
652 655 658 660 663 666 668 670 671 673 709 711 724 727 730 733 740 745 748 750 752 758 763 765 766 768 778 780 784 812
815 818 823 849 853 855 858 861 863 865 866 867 869 870
871 876 877 887 894 895 899 900 902 903 904 908 911 914 923 925 930 931 934 936 937 939 943 945 952 956 959 964 968 970 972 973 977 978
983 1000 1018""".split()}
# forms of a seen species that the excerpts did NOT name -> not confirmed by them
NOT_NAMED={"decidueye","castform-sunny","castform-rainy","castform-snowy","squawkabilly-blue-plumage",
 "squawkabilly-yellow-plumage","squawkabilly-white-plumage","floette-eternal"}
SPECIES_ONLY={"vivillon-icy-snow","floette-eternal","florges-red","alcremie-vanilla-cream-strawberry-sweet","polteageist-phony",
 "maushold-family-of-four","morpeko-full-belly","mimikyu-disguised","palafin-zero","pyroar-male"}
# third-party site says it captured the official roster (288 forms) on 2026-12-03. By reading it against the
# dataset, its forms equal our non-Mega entries except these six.
THIRD_NOT_LISTED={"castform-sunny","castform-rainy","castform-snowy","aegislash-blade",
 "squawkabilly-blue-plumage","squawkabilly-white-plumage"}
ITEMS="""Cheri Berry;Chesto Berry;Pecha Berry;Rawst Berry;Aspear Berry;Leppa Berry;Oran Berry;Persim Berry;Lum Berry;Sitrus Berry;
Occa Berry;Passho Berry;Wacan Berry;Rindo Berry;Yache Berry;Chople Berry;Kebia Berry;Shuca Berry;Coba Berry;Payapa Berry;Tanga Berry;
Charti Berry;Kasib Berry;Haban Berry;Colbur Berry;Babiri Berry;Chilan Berry;Bright Powder;White Herb;Quick Claw;Mental Herb;Choice Band;
King’s Rock;Silver Powder;Focus Band;Scope Lens;Metal Coat;Leftovers;Light Ball;Soft Sand;Hard Stone;Miracle Seed;Black Glasses;Black Belt;
Magnet;Mystic Water;Sharp Beak;Poison Barb;Never-Melt Ice;Spell Tag;Twisted Spoon;Charcoal;Dragon Fang;Silk Scarf;Shell Bell;Leek;Wide Lens;
Muscle Band;Wise Glasses;Expert Belt;Light Clay;Life Orb;Toxic Orb;Flame Orb;Focus Sash;Zoom Lens;Metronome;Iron Ball;Icy Rock;Smooth Rock;
Heat Rock;Damp Rock;Choice Scarf;Shed Shell;Big Root;Choice Specs;Rocky Helmet;Air Balloon;Red Card;Binding Band;Eject Button;Normal Gem;
Weakness Policy;Assault Vest;Gengarite;Gardevoirite;Ampharosite;Venusaurite;Charizardite X;Blastoisinite;Blazikenite;Medichamite;
Houndoominite;Aggronite;Banettite;Tyranitarite;Scizorite;Pinsirite;Aerodactylite;Lucarionite;Abomasite;Kangaskhanite;Gyaradosite;Absolite;
Charizardite Y;Alakazite;Heracronite;Mawilite;Manectite;Garchompite;Latiasite;Latiosite;Roseli Berry;Swampertite;Sceptilite;Sablenite;
Altarianite;Galladite;Audinite;Metagrossite;Sharpedonite;Slowbronite;Steelixite;Pidgeotite;Glalitite;Cameruptite;Lopunnite;Salamencite;
Beedrillite;Adrenaline Orb;Terrain Extender;Electric Seed;Psychic Seed;Misty Seed;Grassy Seed;Mirror Herb;Fairy Feather;Clefablite;
Victreebelite;Starminite;Dragoninite;Meganiumite;Feraligite;Skarmorite;Froslassite;Heatranite;Emboarite;Excadrite;Scolipite;Scraftinite;
Eelektrossite;Chandelurite;Chesnaughtite;Delphoxite;Greninjite;Pyroarite;Floettite;Malamarite;Barbaracite;Dragalgite;Hawluchanite;
Drampanite;Falinksite;Raichunite X;Raichunite Y;Chimechite;Absolite Z;Staraptite;Garchompite Z;Lucarionite Z;Golurkite;Meowsticite;
Crabominite;Golisopite;Scovillainite;Baxcalibrite;Tatsugirinite;Glimmoranite"""
ITEMS=[i.strip() for i in ITEMS.split(";")]
