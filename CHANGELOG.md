# Changelog — integrazione CompitAPP

## 2.0.0

CompitAPP diventa un'**integrazione** di Home Assistant (installabile da HACS) al posto dell'add-on.

- **Due registri**: Argo DidUP Famiglia e **ClasseViva (Spaggiari)**, con un'architettura a provider per aggiungerne altri.
- **Più figli per account**: i figli collegati all'account genitore vengono trovati automaticamente; ognuno è un dispositivo con le sue entità. Si possono aggiungere più account, anche di registri diversi.
- **Configurazione dall'interfaccia**, opzioni modificabili e nuova richiesta della password quando il registro la rifiuta.
- **Entità native**: calendario e lista di cose da fare dei compiti (spuntabili), sensori di compiti, media, ultimo voto, assenze, comunicazioni e note.
- **Card per le dashboard** `custom:compitapp-card`: riepilogo, compiti, andamento voti, orario, comunicazioni, assenze, argomenti delle lezioni e vista famiglia. Tema chiaro e scuro.
- **Mail dei compiti**: servizio `compitapp.riepilogo` con testo e HTML pronti e blueprint per l'invio serale.
- **Eventi** per ogni novità (compiti, voti, assenze, note, comunicazioni, promemoria) e blueprint per le notifiche.
- Corretti i difetti della versione add-on: compiti con testo lungo notificati di nuovo a ogni aggiornamento, circolari non mostrate al secondo figlio della stessa scuola, voti come «7+» o «6½» esclusi dalle medie.
- Con Argo il primo aggiornamento legge l'intero anno scolastico, poi solo le variazioni (comprese le cancellazioni).
