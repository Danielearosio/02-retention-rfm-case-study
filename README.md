# Case study: perché il fatturato di un e-commerce smette di crescere?

Analisi in Python (pandas, matplotlib) di un e-commerce che cresce per 16 mesi e poi si ferma. Obiettivo: capire cosa è cambiato, quantificarlo con un test statistico e proporre azioni concrete.

> **Nota sui dati.** Il dataset è **sintetico**, generato da `generate_data.py` con un seed fisso (è lo stesso del progetto [01-sql-ecommerce-analytics](../01-sql-ecommerce-analytics)). I fenomeni che l'analisi trova sono stati inseriti nel generatore: il valore del progetto sta nel metodo, non nei numeri.

## La domanda di business

Il fatturato mensile cresce quasi senza interruzioni da luglio 2024 a ottobre 2025 (da 6.680 € a 65.351 €), poi si ferma tra i 53.000 e i 65.000 € al mese. A novembre 2025 è cambiata la soglia di spedizione gratuita, da 29 € a 49 €. **La nuova soglia è la causa del rallentamento? E quali clienti stiamo perdendo?**

## Come ho affrontato il problema

1. **Andamento mensile**: ricavo, ordini e valore medio dell'ordine, per capire *cosa* si è fermato.
2. **Retention per coorte**: quanti clienti tornano nei mesi dopo il primo ordine, coorte per coorte.
3. **Riacquisto a 60 giorni**: una metrica più pulita del tasso di riacquisto totale, calcolata solo sui clienti con almeno 60 giorni di storia (altrimenti i clienti recenti sarebbero penalizzati).
4. **Test statistico** prima/dopo il cambio di soglia, con controllo per canale di acquisizione.
5. **Segmentazione RFM** per capire dove sta il valore e dove il rischio.

## Cosa ho trovato

### 1. Gli ordini calano, i carrelli crescono

![Andamento mensile](figures/01_andamento_mensile.png)

Dopo novembre 2025 gli ordini al mese scendono da 571 a 462 e non risalgono sopra i 500. Il valore medio dell'ordine, invece, sale da 115,67 € (maggio-ottobre 2025) a 126,88 € (novembre 2025-aprile 2026). Il rallentamento viene dal numero di ordini, non dal loro valore.

### 2. Il riacquisto crolla, e il calo è statisticamente solido

![Riacquisto nel tempo](figures/04_riacquisto_nel_tempo.png)

La quota di clienti che fa un secondo ordine entro 60 giorni passa dal **18,2%** (primo ordine in luglio-settembre 2025, 807 clienti) al **10,4%** (primo ordine tra novembre 2025 e aprile 2026, 1.872 clienti). Ho escluso ottobre perché la finestra di 60 giorni attraverserebbe il cambio.

| | Valore |
|---|---|
| Differenza | -7,8 punti percentuali |
| Intervallo di confidenza al 95% | da -10,8 a -4,8 punti |
| Statistica z (test a due proporzioni) | -5,55 |
| p-value | 2,9 × 10⁻⁸ |

Il calo c'è **in tutti i canali** (per esempio email dal 26,3% al 14,8%, organic dal 18,3% all'11,4%), e la composizione dei canali tra i nuovi clienti è stabile (paid_social pesa il 18,3% prima e il 18,7% dopo). Quindi non è un effetto di mix: non è che sono arrivati clienti di tipo diverso.

Ordine di grandezza dell'impatto: 1.872 clienti × 7,8 punti ≈ 146 secondi ordini in meno nei primi 60 giorni, circa 18.500 € di ricavo (146 × 126,88 €). È una stima grossolana: considera solo il secondo ordine e non il maggior carrello né gli ordini successivi.

### 3. Le coorti recenti tornano meno

![Retention per coorte](figures/02_retention_coorti.png)

Un mese dopo il primo ordine torna in media il 10,3% dei clienti delle coorti da luglio 2024 a ottobre 2025, contro il 6,2% delle coorti di novembre-dicembre 2025. A sei mesi: 5,9% contro 2,8%.

### 4. `paid_social` è il canale meno fedele

![Riacquisto per canale](figures/03_riacquisto_per_canale.png)

Solo l'8,2% dei clienti `paid_social` ordina di nuovo entro 60 giorni, contro il 20,0% di `referral` e il 19,9% di `email`. Gli intervalli di confidenza (barre nere) non si sovrappongono tra i due estremi: la differenza non è casuale.

### 5. Pochi clienti fedeli, tanti persi

![Segmenti RFM](figures/05_segmenti_rfm.png)

Solo 51 clienti (0,9%) sono "Champions" e 400 (7,0%) "Fedeli"; il 57,6% della base non ordina da oltre 180 giorni. I 1.108 clienti "A rischio" (ultimo ordine tra 90 e 180 giorni fa) sono il bacino più recuperabile.

## Cosa consiglierei

1. **Test A/B sulla soglia.** Il confronto prima/dopo è molto indicativo, ma non è un esperimento. Mostrerei la vecchia soglia a metà dei visitatori per 3-4 settimane e confronterei ricavo per visitatore, non solo valore del carrello.
2. **Soglia intermedia** (per esempio 39 €) o spedizione gratuita solo dal secondo ordine, per non penalizzare chi sta per diventare cliente fedele.
3. **Rivedere `paid_social`**: ottimizzare le campagne per il riacquisto e non per il primo ordine, o spostare budget su `referral` ed `email`.
4. **Campagna di riattivazione** per i clienti "A rischio" prima che diventino "Persi".

## Limiti

- Dati sintetici: i fenomeni trovati sono quelli inseriti nel generatore.
- Il confronto confronta periodi diversi (estate contro inverno): la stagionalità può influire. Un A/B test risolverebbe il dubbio.
- Il test assume clienti indipendenti tra loro e non corregge per confronti multipli.
- Le soglie RFM (60, 90, 180 giorni) sono scelte a mano.

## Dashboard in Power BI

Gli stessi dati, presentati in una dashboard interattiva. File: [`powerbi/dashboard-vendite.pbix`](powerbi/dashboard-vendite.pbix).

![Dashboard Power BI](powerbi/dashboard-vendite.png)

- **Tre indicatori**: ordini, ricavo netto (dopo gli sconti, solo ordini completati) e valore medio dell'ordine.
- **Andamento mensile del ricavo**: cresce fino a ottobre 2025 (circa 65.000 euro) e da novembre oscilla senza più salire.
- **Ricavo per categoria** e un **filtro per canale di acquisizione**, che aggiorna tutti i grafici.

Come l'ho costruita: ho caricato i quattro file CSV (`customers`, `products`, `orders`, `order_items`), ho verificato i collegamenti tra le tabelle e ho creato tre calcoli (ricavo netto, ordini e valore medio ordine).

Attenzione ai decimali: i file CSV usano il punto come separatore decimale. Con Power BI in italiano i prezzi vengono letti 100 volte più grandi (51,99 diventa 5199). Per correggere ho aggiunto `"en-US"` al passaggio "Tipo di colonna modificato" in Power Query, per le tabelle con numeri decimali. Dopo la correzione i totali coincidono con quelli calcolati in Python e SQL (circa 1,06 milioni di euro di ricavo e 119,98 di valore medio ordine).

## Come eseguirlo

```bash
pip install -r requirements.txt
python generate_data.py   # crea data/*.csv
python analysis.py        # stampa le metriche, salva grafici in figures/ e numeri in results/
```

I numeri coincidono con quelli ottenuti in SQL nel progetto 01 (18,2% e 10,4% di riacquisto, 115,67 € e 126,88 € di valore medio ordine, stessi segmenti RFM): lo stesso risultato, calcolato con due strumenti diversi.

## Struttura

```
generate_data.py   genera i dati sintetici (CSV)
analysis.py        analisi, test statistico e grafici
figures/           i 5 grafici usati in questo README
results/           metriche e tabelle in CSV / JSON
```

## Idee per migliorarlo

- Trasformare `analysis.py` in un notebook Jupyter, con più testo e meno codice a vista.
- Aggiungere un modello di sopravvivenza (Kaplan-Meier) per stimare la probabilità di riacquisto nel tempo.
- Costruire una dashboard interattiva (Streamlit o Power BI) con i filtri per canale e periodo.
- Usare un dataset reale al posto di quello sintetico.
