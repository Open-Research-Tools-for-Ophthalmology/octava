import psutil
import logging

processes = []
for proc in psutil.process_iter(['pid', 'name', 'memory_info', 'memory_percent']):
    try:
        print(proc.name())
        if proc.name() == 'OCTAVA':
            info = proc.info
            rss_mb = info['memory_info'].rss / (1024 ** 2)
            logging.info(f"[INFO] PID: {info['pid']:<6} | {info['name']:<25} | {rss_mb:>8.2f} MB")
            processes.append({
                'pid': info['pid'],
                'name': info['name'],
                'rss_mb': rss_mb,
                'percent': info['memory_percent']
            })
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        continue