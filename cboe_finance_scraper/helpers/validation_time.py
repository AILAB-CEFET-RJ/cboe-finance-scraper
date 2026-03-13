import datetime


def is_valid_time():
    """
    Verifica se o horário atual está dentro da janela permitida
    para execução do processo de scraping.

    Esta função é utilizada como um mecanismo de controle para evitar
    que o scraper execute fora do horário desejado. Ela compara o horário
    atual do sistema com um intervalo previamente definido.

    Atualmente o intervalo permitido é entre **08:00 e 18:00**
    (horário brasileiro - UTC−3).

    O retorno da função pode ser utilizado para condicionar a execução
    do scraper dentro de loops, schedulers ou pipelines automatizados.

    Returns
    -------
    bool
        Retorna `True` caso o horário atual esteja dentro da janela
        permitida de execução (entre 08:00 e 18:00).

        Retorna `False` caso o horário esteja fora desse intervalo.

    Notes
    -----
    - O horário considerado é o horário local da máquina onde o script
      está sendo executado.
    - Caso o código esteja rodando em um servidor com timezone diferente,
      pode ser necessário realizar conversão de fuso horário.
      """
  
    now = datetime.datetime.today().time()
    return datetime.time(8, 0, 0) <= now <= datetime.time(18, 0, 0) 