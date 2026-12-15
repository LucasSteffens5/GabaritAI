# Treinamento RF-DETR Medium de 15/12/2026

Run `20261215-073238`, com resolução 576. O checkpoint selecionado foi o da época 42.

- [Resumo do treinamento](summary.json)
- [Métricas de validação](validation_metrics.json) e [de teste](test_metrics.json)
- [Histórico por época](metrics_history.csv) e [ranking das tentativas](leaderboard.csv)
- [Gráficos do treinamento](plots), incluindo o [resumo visual](plots/14_training_summary.png)
- [Exemplos de predição na validação](predictions/validation) e [no teste](predictions/test)
- [Exemplos com anotações de referência](predictions/ground_truth)

O mAP de validação foi 0,531 para IoU de 0,50 a 0,95 e 0,807 para IoU de 0,50. O F1 no teste foi 0,533, com limiar de confiança de 0,20 e IoU de 0,50. Os valores vêm de relatórios distintos.
