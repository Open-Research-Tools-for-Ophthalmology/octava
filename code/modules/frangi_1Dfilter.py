import numpy as np
from scipy.ndimage import correlate1d
from numba import njit, prange
from concurrent.futures import ThreadPoolExecutor


def hessian_filter(I: np.ndarray, sigma: float = 1, I_T=None):
    """
    Compute Hessian derivatives using separable Gaussian derivative kernels.

    The 2D Gaussian is separable:
        G(x, y) = g(x) * g(y)

    The 1D Gaussian and its derivatives are:
        g0(x) = exp(-x**2 / (2*sigma**2)) / (sqrt(2*pi)*sigma)
        g1(x) = -(x / sigma**2) * g0(x)
        g2(x) = (x**2 / sigma**4 - 1 / sigma**2) * g0(x)

    Therefore, the 2D Hessian derivative kernels can be decomposed:
        DGaussxx = outer(g2, g0)
        DGaussxy = outer(g1, g1)
        DGaussyy = outer(g0, g2)

    Applying two consecutive 1D correlations is mathematically
    equivalent to correlation with the corresponding 2D kernel,
    subject to floating-point precision.

    The original kernel radius and zero-padding conditions
    are preserved.
    """
    # Original kernel radius
    size = int(np.round(3 * sigma))

    x = np.arange(-size, size + 1, dtype=np.float64)

    # Gaussian kernel
    exp_term = np.exp(-(x**2) / (2 * sigma**2))

    g0 = exp_term / (np.sqrt(2 * np.pi) * sigma)

    # Gaussian derivatives
    g1 = -(x / sigma**2) * g0

    g2 = ((x**2 / sigma**4) - (1 / sigma**2)) * g0

    # Contiguous transposed image
    if I_T is None:
        I_T = np.ascontiguousarray(I.T)

    def separable_filter(kernel_rows, kernel_cols):

        # Vertical convolution
        temp = correlate1d(
            I_T,
            kernel_rows,
            axis=1,
            mode="constant",
            cval=0.0
        )

        # Restore original orientation
        restored = np.ascontiguousarray(temp.T)

        # Horizontal convolution
        result = correlate1d(
            restored,
            kernel_cols,
            axis=1,
            mode="constant",
            cval=0.0
        )

        return result

    # Execute Hessian derivatives concurrently
    with ThreadPoolExecutor(max_workers=2) as executor:

        future_xx = executor.submit(separable_filter, g2, g0)

        future_xy = executor.submit(separable_filter, g1, g1)

        future_yy = executor.submit(separable_filter, g0, g2)

        Dxx = future_xx.result()
        Dxy = future_xy.result()
        Dyy = future_yy.result()

    return Dxx, Dxy, Dyy

@njit(cache=True, fastmath=False, parallel=True)
def vesselness(Dxx, Dxy, Dyy, Y, var, beta, c):
    """
    Fused normalization, eigenvalue calculation, vesselness calculation and maximum aggregation.
    """

    h, w = Y.shape
    eps = np.finfo(np.float64).eps

    for i in prange(h):
        for j in range(w):
            # Normalize Hessian derivatives
            xx = Dxx[i, j] * var
            xy = Dxy[i, j] * var
            yy = Dyy[i, j] * var

            # Calculate eigenvalues
            tmp = np.sqrt((xx - yy)**2 + 4.0 * xy**2)

            eig1 = 0.5 * (xx + yy + tmp)
            eig2 = 0.5 * (xx + yy - tmp)

            # Sort eigenvalues by magnitude
            if abs(eig1) > abs(eig2):
                m1 = eig1
                m2 = eig2
            else:
                m1 = eig2
                m2 = eig1
            
            # Avoid division by zero
            if m1 == 0.0:
                m1 = eps

            # Calculate vesselness
            if m1 > 0.0:
                response = 0.0

            else:
                mratio = (m2 / m1)**2
                response = np.exp(-mratio / beta) * (1.0 - np.exp(-(m1**2 + m2**2) / c))

            # Update maximum vesselness
            if np.isnan(response) or response > Y[i, j]:
                Y[i, j] = response
            
def frangi_1Dfilter(X: np.ndarray, opts: dict) -> np.ndarray:
    """
    Optimized separable Frangi filter with fused Numba vesselness calculation
    """

    X = np.ascontiguousarray(X, dtype=np.float64)

    X_T = np.ascontiguousarray(X.T)

    sigmas = np.arange(
        opts['sigmarange'][0],
        opts['sigmarange'][1] + 1,
        opts['sigmastepsize']
    )

    sigmas = np.sort(sigmas)

    if sigmas.size == 0:
        raise ValueError("No valid sigma values")

    beta = 2.0 * (opts['correctionconst1'] ** 2)
    c = 2.0 * (opts['correctionconst2'] ** 2)

    Y = np.zeros(X.shape, dtype=np.float64)

    for sigma in sigmas:

        # Separable Hessian calculation

        Dxx, Dxy, Dyy = hessian_filter(X, sigma, X_T)

        # Fused Numba calculation

        vesselness(Dxx, Dxy, Dyy, Y, float(sigma**2), beta, c)

        # Release Hessian arrays
        del Dxx, Dxy, Dyy

    return Y