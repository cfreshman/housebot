def position_kind(geometry):
    """A valid map frame tells us how to read coordinates, not what they mean."""
    kind=geometry.get('type')
    if kind=='projected-search-sphere':
        return 'search-area'
    if kind=='historical-scan-surface-point':
        face=(geometry.get('scanContext')or{}).get('firstFace')
        if face=='back':return 'reverse-surface'
        return 'surface-estimate'
    if kind=='measured-map-anchor':return 'historical-anchor'
    if kind=='conditional-floor-contact':return 'floor-estimate'
    return 'position-estimate' if kind else 'unspecified'


def position_note(category):
    if category=='search-area':return 'Center of a region investigated. This does not locate an object within the region.'
    if category=='reverse-surface':return 'The ray first crossed the reverse side of a scan surface. The target depth remains unresolved.'
    if category=='surface-estimate':return 'Historical surface on this line of sight. It may be behind or in front of the target.'
    if category=='floor-estimate':return 'Conditional on a full upright target standing on the visible floor.'
    return 'Historical location information. No current presence or identity confirmation.'
