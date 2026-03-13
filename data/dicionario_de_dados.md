# Dicionário de dados

| Nome da coluna               | Descrição                                     | Tipo de dado |
|------------------------------|-----------------------------------------------|--------------|
| `File_Date`                  | Data e hora da máquina                        | Timestamp    |
| `Company`                    | Nome da Companhia                             | Texto        |
| `Date`                       | Data do CBOE                                  | Date         |
| `Time`                       | Hora do CBOE                                  | Time         |
| `Shares_Top_of_Book`         | Quantidade de ações vendidas no `Top of book` | Numérico     |
| `Prices_Top_of_Book`         | Preço das ações no `Top of book`              | Numérico     |
| `Price_of_One_Share`         | Preço das últimas ações negociadas            | Numérico     |
| `Number_of_Shares_Sold`      | Quantitativo das últimas ações negociadas     | Numérico     |
| `Transaction_type`           | Tipo de transação do `Top of book`            | Categórico   |

Abaixo segue o exemplo de um dataframe com os dados coletados.

!['Dados coletados do CBOE em um dataframe'](../images/1_dados_coletados.png)

Na sequência, temos um print de como são mostrados os dados no CBOE.

!['Dados no CBOE'](../images/2_dados_cboe.png)

**OBS.: O site do `CBOE` atualiza a cada dez segundos**
