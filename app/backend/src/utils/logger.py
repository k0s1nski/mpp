import logging
import os
from pathlib import Path

# Standard formatter used across all loggers
STANDARD_FORMAT = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
STANDARD_DATEFMT = '%Y-%m-%d %H:%M:%S'

# Centralized logger configuration
class UnifiedLogger:
    """Unified logging utility for the entire application.
    
    Ensures all loggers in the application use the same formatting method
    and configuration. Uses a singleton pattern to maintain consistency.
    """
    
    _instance = None
    _initialized = False
    _formatter = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(UnifiedLogger, cls).__new__(cls)
        return cls._instance
    
    def __init__(self):
        if UnifiedLogger._initialized:
            return
        
        UnifiedLogger._initialized = True
        
        self.log_dir = Path(os.getenv("LOG_DIR", "logs"))
        self.log_dir.mkdir(parents=True, exist_ok=True)
        
        # Create the standard formatter (shared across all handlers)
        UnifiedLogger._formatter = logging.Formatter(
            STANDARD_FORMAT,
            datefmt=STANDARD_DATEFMT
        )
        
        # Create the root application logger
        self.logger = logging.getLogger("trading_app")
        self.logger.setLevel(logging.DEBUG)
        self.logger.propagate = False  # Prevent double logging at root
        
        # Remove any existing handlers to avoid duplicates
        self.logger.handlers.clear()
        
        # File handler - logs everything
        log_file = self.log_dir / "trading_app.log"
        file_handler = logging.FileHandler(log_file)
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(UnifiedLogger._formatter)
        
        # Console handler - logs info and above
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.DEBUG)
        console_handler.setFormatter(UnifiedLogger._formatter)
        
        # Add handlers
        self.logger.addHandler(file_handler)
        self.logger.addHandler(console_handler)
    
    def get_logger(self, module_name: str = None) -> logging.Logger:
        """Get a logger instance for a specific module.
        
        All loggers returned by this method will use the standard formatting
        and configuration. Child loggers automatically inherit from the root
        logger through Python's logging hierarchy.
        
        Args:
            module_name: Name of the module using the logger. If None, returns the root logger.
        
        Returns:
            logging.Logger: Configured logger instance for the module with standard formatting.
        """
        if module_name:
            logger = logging.getLogger(f"trading_app.{module_name}")
            # Ensure child loggers propagate to parent and don't add duplicate handlers
            logger.propagate = True
            logger.setLevel(logging.DEBUG)
            # Clear any handlers that might have been added directly to this logger
            logger.handlers.clear()
            return logger
        return self.logger


# Create singleton instance
_unified_logger = UnifiedLogger()


def get_logger(module_name: str = None) -> logging.Logger:
    """Get a logger instance for a specific module.
    
    All loggers returned by this function use the same standard formatting method:
    '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    
    This is the primary interface for getting loggers in the application.
    All modules should use this function instead of setup_logger().
    
    Args:
        module_name: Name of the module (e.g., 'news_sync', 'main', 'websocket')
                    If None, returns the root logger.
    
    Returns:
        logging.Logger: Configured logger instance with standard formatting
    
    Example:
        from utils.logger import get_logger
        
        logger = get_logger('news_sync')
        logger.info("Starting workflow...")
        logger.debug("Debug details")
        logger.error("An error occurred", exc_info=True)
    """
    return _unified_logger.get_logger(module_name)


def setup_logger(name):
    """Legacy function for backward compatibility.
    
    Deprecated: Use get_logger() instead.
    This function is kept for backward compatibility only.
    """
    return get_logger(name)