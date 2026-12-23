# Hand-transcribed on 2026-12-23 from web pages (NOT machine-scraped). Re-verify before production use.
RETRIEVED="2026-12-23"
PZ="https://www.pokemon-zone.com/champions/tournaments/vgc/2027-las-vegas-pokemon-vgc-regional-championships/"
VH="https://vgchistory.com/tournaments/regional-las-vegas-2027"
OFF="https://www.pokemon.com/us/play-pokemon/worlds/2026/vgc-masters"
PB="https://pokebase.app/pokemon-champions/tournaments/6a94f91567e8feeaf2ac331a"
# (label, teams, usage%, win%, day2%, day2 n, topcut%, topcut n); pokemon-zone groups Megas under the base species
PZ_ROWS=[("rillaboom",448,45.7,50.7,14.3,64,1.6,7),("sneasler",405,41.3,50.9,16.0,65,3.2,13),("incineroar",343,35.0,50.2,13.1,45,1.7,6),
("kingambit",298,30.4,51.9,16.8,50,2.3,7),("raichu",287,29.3,50.6,14.6,42,1.7,5),("garchomp",220,22.4,49.7,12.7,28,1.4,3),
("basculegion",217,22.1,52.8,18.4,40,1.8,4),("salamence",191,19.5,50.4,14.1,27,2.6,5),("charizard",191,19.5,49.0,13.1,25,1.6,3),
("farigiraf",165,16.8,50.3,13.9,23,1.8,3),("floette",164,16.7,51.6,16.5,27,1.2,2),("archaludon",144,14.7,48.8,12.5,18,1.4,2),
("gholdengo",144,14.7,48.0,11.1,16,0.7,1),("milotic",140,14.3,51.2,16.4,23,4.3,6)]
# (pokemon_id, teams, usage%, day2%) ; vgchistory separates Megas
VH_ROWS=[("rillaboom",450,45.7,14.2),("sneasler",406,41.3,16.0),("incineroar",342,34.8,12.9),("kingambit",299,30.4,17.1),
("raichu-mega-y",253,25.7,15.0),("basculegion-male",221,22.5,19.0),("salamence-mega",192,19.5,14.1),("charizard-mega-y",187,19.0,13.4),
("farigiraf",165,16.8,13.3),("floette-mega",163,16.6,16.0),("froslass-mega",90,9.1,20.0),("volcarona",90,9.1,16.7),
("sylveon",88,8.9,15.9),("delphox-mega",59,6.0,11.9),("armarouge",57,5.8,26.3)]
# Top 16 Las Vegas teams as listed by pokemon-zone (base species unless a distinct form is shown; 'f:' marks female)
VEGAS=[("Raghav Malaviya","15-2-0","kingambit garchomp farigiraf torkoal delphox venusaur"),
("Ian Holdeman","14-3-0","sneasler incineroar rillaboom froslass milotic garchomp"),
("Conner Pietrusinski","13-3-0","froslass volcarona kingambit salamence basculegion-male sneasler"),
("Joseph Ugarte","13-3-0","farigiraf incineroar charizard sylveon venusaur garchomp"),
("Benny Vasquez","12-3-0","kingambit incineroar sneasler delphox sinistcha floette-eternal"),
("Ethan Rauchwerk","12-3-0","armarouge sneasler milotic indeedee-female raichu froslass"),
("Thomas Irwin","12-3-0","rillaboom sneasler charizard incineroar dragapult milotic"),
("Devyn Powers","12-3-0","dragonite gengar swampert archaludon pelipper grimmsnarl"),
("Ben Grissmer","12-2-0","indeedee-female sneasler whimsicott blastoise armarouge gardevoir"),
("Alexavier Alvarez","12-2-0","rillaboom floette-eternal basculegion-male salamence sneasler incineroar"),
("Shub Singh","12-2-0","whimsicott charizard sneasler basculegion-male kingambit salamence"),
("Montana Mott","12-2-0","sneasler dragonite kingambit rillaboom froslass basculegion-male"),
("Ian Larson","11-3-0","milotic gardevoir gengar arcanine-hisui sneasler indeedee-female"),
("James Baek","11-3-0","raichu rillaboom milotic arcanine-hisui kingambit salamence"),
("Vincent-Demetrio Young","11-3-0","rillaboom staraptor milotic arcanine-hisui raichu gholdengo"),
("Aaron Brok","11-3-0","raichu sneasler pelipper golisopod basculegion-female archaludon")]
# Worlds 2026 Masters. Teams only where the retrieved text listed all six.
WORLDS=[(1,"Takuma Yamazaki","JP","floette-eternal basculegion-male kingambit dragonite garchomp sneasler"),
(2,"Hiroshi Onishi","JP","kingambit basculegion-male garchomp charizard whimsicott floette-eternal"),
(3,"Zachary Weed","US","froslass sneasler lycanroc-midday basculegion-male kingambit scovillain"),
(4,"João Felipe Leite","BR",None),(5,"Antonio Sánchez","ES",None),(6,"Yuya Wakasugi","JP",None),
(7,"Stefano Greppi","IT",None),(8,"Giovanni Piscitelli","IT",None)]
