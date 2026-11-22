"""Approved notices for the pilot output choices."""
import shutil

ARCHIVE_OFF = (
    "Turning off the raw-output archive means you may lose the files needed to recheck an energy, "
    "investigate a failed search or restart a calculation after cluster storage expires. The report, "
    "diagram, file fingerprints, gate verdicts and decision record will be kept."
)
LARGE_FILES = (
    "Large calculation files ({names_or_count}) will use {size} at {location}. "
    "Raw archiving is {archive_setting}. Available space is {free_space_or_unknown}."
)


def large_files(inventory, settings, destination):
    threshold = settings['large_file_bytes']
    total = sum(item['size'] for item in inventory.values())
    if total < threshold:
        return None
    names = [name for name, item in inventory.items() if item['size'] >= threshold]
    try:
        free = f'{shutil.disk_usage(destination).free:,} bytes'
    except OSError:
        free = 'unknown'
    return LARGE_FILES.format(names_or_count=', '.join(names) if names else f'{len(inventory)} files',
                              size=f'{total:,} bytes', location=str(destination),
                              archive_setting='on' if settings['archive_raw'] else 'off',
                              free_space_or_unknown=free)
