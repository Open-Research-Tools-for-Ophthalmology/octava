import numpy as np
from scipy.ndimage import median_filter, convolve, correlate1d
from skfuzzy.cluster import cmeans

def gaussian_kernel(size: int, sigma: float) -> np.ndarray:
    """
    Generate a 2D Gaussian kernel.

    Parameters:
    - size: The width and height of the square kernel (must be an odd number for symmetry).
    - sigma: The standard deviation of the Gaussian distribution.

    Returns:
    - A 2D NumPy array representing the normalized Gaussian kernel.
    """
    # Create a 1D array of evenly spaced values from -size//2 to size//2
    ax = np.linspace(-(size // 2), size // 2, size)
    # Create 2D coordinate grids from the 1D array (meshgrid of x and y)
    xx, yy = np.meshgrid(ax, ax)
    # Compute the 2D Gaussian function on the grid
    kernel = np.exp(-(xx ** 2 + yy ** 2) / (2.0 * sigma ** 2))
    # Normalize the kernel so that the sum of all elements equals 1
    return kernel / np.sum(kernel)


def smooth_function(h, X):
    """
    Apply 2D convolution to smooth the input image using the given kernel, with edge padding handled by mirrored expansion.

    Parameters:
    - h: 2D NumPy array representing the convolution kernel (e.g., Gaussian filter)
    - X: 2D NumPy array representing the input image

    Returns:
    - A 2D NumPy array of the same shape as X, containing the smoothed image
    """
    Mx, My = h.shape
    nx = (Mx - 1) // 2
    ny = (My - 1) // 2
    Xe = iexpansion(X, nx, ny)
    fXe = convolve(Xe, h, mode='constant', cval=0.0)
    return fXe[nx:-nx, ny:-ny]


def iexpansion(X:np.ndarray, nx:int, ny:int) -> np.ndarray:
    """
    Expand the input image by mirroring its borders.

    Parameters:
    - X: 2D NumPy array (input image or matrix)
    - nx: Number of rows to expand at the top and bottom
    - ny: Number of columns to expand at the left and right

    Returns:
    - A 2D NumPy array with mirrored padding added on all sides
    """
    Xn = np.flipud(X)[-nx:, :]
    Xs = np.flipud(X)[:nx, :]
    Xe = np.fliplr(X)[:, :ny]
    Xw = np.fliplr(X)[:, -ny:]
    Xr = np.flipud(np.fliplr(X))                # flip both axes once
    Xne = Xr[-nx:, :ny]                         # top-right corner
    Xno = Xr[-nx:, -ny:]                        # top-left corner
    Xse = Xr[:nx, :ny]                          # bottom-right corner
    Xso = Xr[:nx, -ny:]                         # bottom-left corner


    top = np.hstack((Xno, Xn, Xne))
    mid = np.hstack((Xw, X, Xe))
    bot = np.hstack((Xso, Xs, Xse))

    return np.vstack((top, mid, bot))


def trapezoid_fuzzy_membership(x, a, b, c, d):
    """Evaluate a trapezoidal fuzzy-membership function over the input array."""
    x = x.astype(np.float64)
    if (b < a) or (c < b) or (d < c):
        raise ValueError('Bad params')

    y = np.zeros_like(x, dtype=np.float64)
    eps = 1e-12

    if a == b:
        y += ((x - c) * (-1) / max(d - c, eps) + 1) * ((x > c) & (x < d))
        y += (x <= c)
    elif b == c:
        y += (x - a) / max(b - a, eps) * ((x > a) & (x <= b))
        y += ((x - c) * (-1) / max(d - c, eps) + 1) * ((x > c) & (x < d))
    elif c == d:
        y += (x - a) / max(b - a, eps) * ((x > a) & (x < b))
        y += (x >= b)
    else:
        y += (x - a) / max(b - a, eps) * ((x > a) & (x < b))
        y += ((x >= b) & (x <= c))
        y += ((x - c) * (-1) / max(d - c, eps) + 1) * ((x > c) & (x < d))

    return np.clip(y, 0, 1)

def gaussian_smooth_1d(X, size=11, sigma=1.5):
    """
    Apply seperable Gaussian smoothing using two 1D convolutions.
    """

    # Generate 1D Gaussian kernel
    ax = np.arange(-(size // 2), size // 2 + 1, dtype=np.float64)

    kernel = np.exp(-(ax ** 2) / (2 * sigma ** 2))

    # Normalize kernel
    kernel /= np.sum(kernel)

    # Vertical convolution
    temp = correlate1d(X, kernel, axis=0, mode="reflect")

    # Horizontal convolution
    result = correlate1d(temp, kernel, axis=1, mode="reflect")

    return result

def fuzzy_thresholding(X:np.ndarray, nth:int, w:int) -> np.ndarray:
    """
    Perform fuzzy thresholding on an input image using Fuzzy C-Means clustering and trapezoidal fuzzy membership functions, followed by median filtering.

    Parameters:
    - X: 2D numpy array (grayscale image)
    - nth: Number of fuzzy thresholds (clusters)
    - w: Window size for median filtering

    Returns:
    - Y: 2D numpy array of class labels (1-based) for each pixel
    """
    X = X.astype(np.float64)

    # Normalize the image using mean ± 2*std range
    sigmaX = np.std(X)
    muX = np.mean(X)
    mask = (X > (muX - 2 * sigmaX)) & (X < (muX + 2 * sigmaX))
    norma = np.max(X[mask])
    X = X / norma

    # Apply Gaussian smoothing
    gX = gaussian_smooth_1d(X, size=11, sigma=1.5)

    # Old Fuzzy C-means clustering
    # data = gX.flatten()[np.newaxis, :]
    # cntr, u, _, _, _, iterations, fpc = cmeans(data, nth, 2, error=1e-5, maxiter=100)

    # Flatten all smoothed image pixels
    flat = gX.ravel()

    # Use 5% of the pixels for FCM
    sample_size = int(flat.size * 0.05)

    # Fixed random seed
    rng = np.random.default_rng(42)

    # Select random pixels without replacement
    indices = rng.choice(flat.size, size=sample_size, replace=False)

    # Prepare the sampled data for FCM
    data = flat[indices].reshape(1, -1)

    cntr, u, _, _, _, iterations, fpc = cmeans(data, nth, 2, error=1e-5, maxiter=100, seed=42)

    Xfcm = np.sort(cntr.flatten())

    max_gX = np.max(gX)
    min_gX = np.min(gX)

    # Process membership classes individually to reduce memory allocation

    best_membership = None
    Y = np.ones(X.shape, dtype=np.intp)

    for imax in range(nth):

        # Preserve original membership parameters
        if imax == 0:
            a1 = a2 = min_gX
            a3 = Xfcm[0]
            a4 = Xfcm[1]

        elif imax == nth -1:
            a1 = Xfcm[-2]
            a2 = Xfcm[-1]
            a3 = a4 = max_gX

        else:
            a1 = Xfcm[imax - 1]
            a2 = a3 = Xfcm[imax]
            a4 = Xfcm[imax + 1]

        # Calculate membership for current class
        membership = trapezoid_fuzzy_membership(X, a1, a2, a3, a4)

        # Immediately apply median filtering
        filtered = median_filter(membership, size=(w,w), mode="constant", cval=0.0)

        del membership

        # Initialize using first class
        if best_membership is None:

            best_membership = filtered

        else:

            # Preserve original argmax behaviour
            better = ((filtered > best_membership) | (np.isnan(filtered) & ~np.isnan(best_membership)))

            best_membership[better] = filtered[better]

            Y[better] = imax + 1

            del better

        del filtered

    return Y
