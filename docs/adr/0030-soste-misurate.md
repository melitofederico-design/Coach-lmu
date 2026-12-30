# ADR-0030: il costo di una sosta, misurato

**Stato:** accettata, 30/12/2026. Provata sulle registrazioni vere.

## Contesto
Con 0 s persi per sosta il piano da 8 ore aveva una sosta di troppo, e l'app non lo diceva. Nelle registrazioni c'è un passaggio in corsia senza fermarsi (43,4 s da ingresso a uscita) e un rifornimento non seguito dalla ripartenza (3,99 l/s, energia 2,5 %/s).

## Decisione
- Due misure separate, che possono venire da passaggi diversi: il tempo perso in corsia (dipende dalla pista) e la velocità di rifornimento (dipende dall'auto).
- **Tempo perso** = da 300 m prima della corsia a 500 m dopo, meno il rifornimento, meno il tempo usuale nello stesso tratto. Mediana delle soste complete. Se ci sono solo passaggi senza fermarsi, manca il tempo da fermo, quindi il valore corregge soltanto un numero più basso.
- **Rifornimento** da vuoto a pieno, per ciò che limita lo stint. Benzina ed energia entrano insieme: conta la più lenta.
- **Gomme** (0.23.0): il cambio è riconosciuto dall'usura che risale. Il tempo è quello in più rispetto a una sosta senza gomme, così non serve sapere se LMU le cambia insieme al rifornimento. Senza una sosta di confronto non si misura nulla. Nel piano il cambio cade ogni N soste, 2 all'inizio, come fa la squadra del pilota.
- Non contano: il rifornimento dal menu in garage, le partenze dal garage, le pause sopra 180 s.
- Un valore scritto a mano resta. Sotto 15 s la pagina avvisa.
- Ogni registrazione viene letta una volta sola; i passaggi restano in `sessions.stops`.

## Misura
| Piano da 8 ore, Mustang a Indianapolis | Prima | Dopo |
|---|---|---|
| Perso per sosta / da vuoto a pieno | 0 s / 52 s | 45 s / 40 s |
| Soste | 8, l'ultimo stint di 2 giri | 7 |

I 45 s vengono da un solo passaggio con un avvicinamento lento (47-90 km/h): in gara possono essere meno. Il numero di soste è 7 anche con 35 s.

## Registrazioni proposte di nuovo
`recordings-seen.json` fino alla 0.21.0 era una lista che conteneva anche uscite mai aggiunte per errore. Il formato nuovo la ignora: quei file vengono riletti una volta e proposti se hanno giri. Chi aveva scelto di ignorarne una la rivede una volta.
