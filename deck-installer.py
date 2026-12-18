"""Launch the dedicated Steam Deck installer in Desktop Mode."""
from patch_gui import main
from standalone import deck

if __name__ == '__main__':
    main(installer=deck)
